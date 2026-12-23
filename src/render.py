"""Python port of the engines' ``render.mjs`` (puppeteer-core) on top of raw CDP (src/cdp.py).

Run from an engine project folder (the one holding ``studio.html``)::

    python -m src.render --sheet=0.5,1,1.5 [--cols=3] [--w=640] --out=out/check/a.jpg
    python -m src.render --strip=2.0:2.5 [--cols=6] [--w=320] [--every=1] --out=out/check/strip.jpg
    python -m src.render --sheet=2.1 --crop=760,300,400,400 --w=600 --out=out/face.jpg
    python -m src.render --stills=1.2,3.4 --out=out/stills
    python -m src.render --frames [--range=0:8] [--workers=2] [--no-cache]   # JPEG frames -> out/frames (resumable)
    python -m src.render --encode --out=out/video.mp4                         # out/frames -> MP4
    python -m src.render --clip [--range=0:4] --out=out/video.mp4             # straight to MP4
    python -m src.render --png [--loop=name] --out=out/png                    # PNG sequence

The page contract is unchanged: ``window.ready``, ``window.renderAt(t, type, q)``, ``window.renderSheet(...)``,
``DUR``, ``PROJECT``, optional ``SHOTS`` / ``LOOPS``. CPU only: software GL, 2 workers by default.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable

from .cdp import Browser, BrowserNotFound, CDPError, Page, find_browser

# JPEG frames decode as full-range (yuvj420p); convert to tv range and say so, or players show washed-out video.
TV_RANGE = ["-vf", "scale=out_range=tv", "-pix_fmt", "yuv420p", "-color_range", "tv"]
X264 = ["-c:v", "libx264", "-preset", "fast", "-crf", "20"]  # CPU-friendly default for laptops without a GPU
CPU_GL_ARGS = ["--allow-file-access-from-files", "--disable-gpu", "--use-angle=swiftshader", "--enable-unsafe-swiftshader",
               "--disable-renderer-backgrounding", "--disable-background-timer-throttling",
               "--disable-backgrounding-occluded-windows"]
FRAMES_DIR = "out/frames"
DEFAULT_WORKERS = 2


# ---------------------------------------------------------------------------------------------------------------------
def parse_args(argv: list[str]) -> dict[str, Any]:
    """``--key=value`` / ``--flag`` -> dict (same shape render.mjs used)."""
    out: dict[str, Any] = {}
    for a in argv:
        k, _, v = a.lstrip("-").partition("=")
        out[k] = v if _ else True
    return out


def times(s: Any) -> list[float]:
    return [float(x) for x in str(s).split(",")]


def span(s: Any) -> tuple[float, float]:
    a, b = str(s).split(":")
    return float(a), float(b)


def fields(s: Any) -> list[Any]:
    """Comma-separated fields, keeping commas inside parentheses; numeric fields become numbers."""
    out: list[str] = []
    depth, cur = 0, ""
    for ch in str(s):
        if ch == "," and not depth:
            out.append(cur)
            cur = ""
            continue
        depth += 1 if ch == "(" else -1 if ch == ")" else 0
        cur += ch
    out.append(cur)
    res: list[Any] = []
    for v in out:
        try:
            res.append(float(v) if "." in v or "e" in v.lower() else int(v))
        except ValueError:
            res.append(v)
    return res


def data_url_bytes(url: str) -> bytes:
    import base64
    return base64.b64decode(url[url.index(",") + 1:])


# ---------------------------------------------------------------------------------------------------------------------
class SlotPool:
    """Machine-wide render slots as lock files, so many agents rendering at once do not make Chrome loads time out.

    A slot whose owner died is taken back. Bulk renders (--frames/--clip/--png) use their own small pool.
    """

    def __init__(self, bulk: bool) -> None:
        self.dir = Path(tempfile.gettempdir()) / ("reelreanimate_render_slots" + ("_bulk" if bulk else ""))
        env = "BULK_RENDER_SLOTS" if bulk else "RENDER_SLOTS"
        self.slots = int(os.environ.get(env, 1 if bulk else 4))
        self.held: Path | None = None

    @staticmethod
    def _alive(pid: int) -> bool:
        try:
            os.kill(pid, 0)
            return True
        except PermissionError:
            return True
        except (OSError, ValueError):
            return False

    def take(self, log: Callable[[str], None] = print) -> Path:
        self.dir.mkdir(parents=True, exist_ok=True)
        waited = 0
        while True:
            for i in range(self.slots):
                f = self.dir / f"slot{i}"
                try:
                    fd = os.open(f, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                    os.write(fd, str(os.getpid()).encode())
                    os.close(fd)
                    self.held = f
                    return f
                except FileExistsError:
                    try:
                        if not self._alive(int(f.read_text() or 0)):
                            f.unlink(missing_ok=True)
                    except (OSError, ValueError):
                        pass
            waited += 1
            if waited % 30 == 0:
                log(f"waiting for a render slot ({self.slots} in use machine-wide)...")
            time.sleep(1)

    def release(self) -> None:
        if self.held:
            self.held.unlink(missing_ok=True)
            self.held = None


# ---------------------------------------------------------------------------------------------------------------------
class Renderer:
    """Opens studio.html pages in one headless browser and calls the page's render functions."""

    def __init__(self, project: str | os.PathLike = ".", *, fps: float = 24, chrome: str | None = None,
                 loop: str | None = None, log: Callable[[str], None] = print) -> None:
        self.project = Path(project).resolve()
        self.fps = fps
        self.chrome = chrome
        self.loop = loop
        self.log = log
        self.browser: Browser | None = None
        self._pages: list[Page] = []

    def __enter__(self) -> "Renderer":
        studio = self.project / "studio.html"
        if not studio.is_file():
            raise FileNotFoundError(f"studio.html not found in {self.project}")
        self.browser = Browser(self.chrome, extra_args=CPU_GL_ARGS).start()
        return self

    def __exit__(self, *exc: object) -> None:
        for p in self._pages:
            try:
                p.close()
            except Exception:
                pass
        if self.browser:
            self.browser.close()

    def open_page(self, tag: str = "") -> Page:
        assert self.browser
        page = self.browser.new_page("about:blank", width=1920, height=1080)
        page.on_console = lambda kind, text: self.log(f"[page{tag}] {text}") if kind in ("error", "warning", "pageerror") else None
        url = (self.project / "studio.html").as_uri() + "?render"
        for k in range(1, 4):  # web fonts come over the network: retry a slow load instead of dying mid-render
            try:
                page.navigate(url, wait="networkidle0", timeout=90)
                break
            except (TimeoutError, CDPError) as e:
                if k >= 3:
                    raise
                self.log(f"[page{tag}] slow load ({e}); retrying")
        page.wait_for("window.ready === true", timeout=60)
        if self.loop:
            ok = page.evaluate(f"(function(n){{ if(!LOOPS[n]) return false; window.LOOP = LOOPS[n]; return true; }})({json.dumps(self.loop)})", False)
            if not ok:
                raise SystemExit(f'no loop named "{self.loop}"')
        self._pages.append(page)
        return page

    @staticmethod
    def frame_of(page: Page, t: float, kind: str = "image/jpeg", q: float | None = None) -> bytes:
        url = page.evaluate(f"window.renderAt({t!r}, {json.dumps(kind)}, {json.dumps(q)})")
        return data_url_bytes(url)

    @staticmethod
    def length_of(page: Page) -> float:
        return float(page.evaluate("window.LOOP ? window.LOOP.len : DUR", False))

    def sheet(self, ts: list[float], cols: int, width: int, crop: list[float] | None = None, at: list[Any] | None = None) -> tuple[bytes, list[float]]:
        page = self.open_page()
        res = page.evaluate(f"window.renderSheet({json.dumps(ts)}, {cols}, {width}, {json.dumps(crop)}, {json.dumps(at)})")
        return data_url_bytes(res["url"]), res.get("ms", [])


# ---------------------------------------------------------------------------------------------------------------------
def frame_keyer(r: Renderer) -> Callable[[int], str | None]:
    """Frame cache key = hash(shared files) + hash(the scene file that draws the frame's shot).

    Shared: studio.html, src/ outside src/scenes/, assets/ (size + mtime). Shots come from the page (``SHOTS``);
    a page without SHOTS gets no cache.
    """
    probe = r.open_page()
    shots = probe.evaluate("typeof SHOTS !== 'undefined' ? SHOTS.map(s => [s[0], String(s[1])]) : []", False) or []
    probe.close()
    if not shots:
        return lambda i: None
    root = r.project

    def walk(d: Path) -> list[Path]:
        return sorted(p for p in d.rglob("*") if p.is_file()) if d.exists() else []

    h = hashlib.sha1()
    shared_files = [root / "studio.html"] + [p for p in walk(root / "src") if "scenes" not in p.relative_to(root / "src").parts[:1]] + walk(root / "assets")
    for f in sorted(shared_files, key=lambda p: p.as_posix()):
        st = f.stat()
        h.update(f.read_bytes() if f.suffix in (".js", ".json", ".html", ".css") else f"{f}:{st.st_size}:{st.st_mtime_ns // 1_000_000}".encode())
    shared = h.hexdigest()
    scenes = [(p, p.read_text(encoding="utf8", errors="replace")) for p in walk(root / "src" / "scenes")]
    keys: list[str] = []
    for _, src in shots:
        own = next((txt for _, txt in scenes if src in txt), src)
        keys.append(hashlib.sha1((shared + own).encode()).hexdigest()[:16])
    starts = [s[0] for s in shots]

    def key_of(i: int) -> str:
        t = i / r.fps
        k = 0
        while k + 1 < len(starts) and t >= starts[k + 1]:
            k += 1
        return keys[k]

    return key_of


def _atomic_write(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def render_frames(r: Renderer, a: float | None = None, b: float | None = None, workers: int = DEFAULT_WORKERS,
                  use_cache: bool = True, frames_dir: str = FRAMES_DIR) -> int:
    """Parallel, resumable JPEG frame render. Each worker pulls the next missing or stale frame. Returns frames drawn."""
    probe = r.open_page()
    length = r.length_of(probe)
    probe.close()
    a = 0.0 if a is None else a
    b = length if b is None else b
    out = r.project / frames_dir
    out.mkdir(parents=True, exist_ok=True)
    first, last = round(a * r.fps), min(int(-(-length * r.fps // 1)) - 1, round(b * r.fps) - 1)
    key_of = frame_keyer(r) if use_cache and not r.loop else (lambda i: None)
    man_path = out / "manifest.json"
    try:
        m = json.loads(man_path.read_text())
        man: dict[str, str] = m["frames"] if m.get("fps") == r.fps else {}
    except (OSError, ValueError, KeyError):
        man = {}
    todo: list[int] = []
    stale = 0
    for i in range(first, last + 1):
        f = out / f"f{i:05d}.jpg"
        k = key_of(i)
        if not f.exists() or f.stat().st_size < 1000:
            todo.append(i)
        elif k and man.get(str(i)) != k:
            todo.append(i)
            stale += 1
    r.log(f"{len(todo)} frames to render ({stale} changed since last render, {last - first + 1 - len(todo)} cached), {workers} workers")
    lock = threading.Lock()
    state = {"next": 0, "done": 0}
    start = time.time()
    errors: list[BaseException] = []

    def save_man() -> None:
        _atomic_write(man_path, json.dumps({"fps": r.fps, "frames": man}).encode())

    def work(w: int) -> None:
        try:
            page = r.open_page(f"#{w}")
            while True:
                with lock:
                    if state["next"] >= len(todo) or errors:
                        return
                    i = todo[state["next"]]
                    state["next"] += 1
                buf = r.frame_of(page, i / r.fps, "image/jpeg", 0.94)
                _atomic_write(out / f"f{i:05d}.jpg", buf)
                with lock:
                    k = key_of(i)
                    if k:
                        man[str(i)] = k
                    state["done"] += 1
                    d = state["done"]
                    if d % 24 == 0 or d == len(todo):
                        save_man()
                        el = time.time() - start
                        r.log(f"frame {d}/{len(todo)}  {el / d * 1000:.0f} ms/frame effective  eta {(len(todo) - d) * el / d / 60:.1f} min")
        except BaseException as e:  # noqa: BLE001 - surfaced after join
            errors.append(e)

    threads = [threading.Thread(target=work, args=(w,), daemon=True) for w in range(max(1, workers))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    with lock:
        save_man()
    if errors:
        raise errors[0]
    return len(todo)


def audio_from_config(project: Path) -> str | None:
    """PROJECT.audio read from src/config.js (encoding has no page to ask)."""
    cfg = project / "src" / "config.js"
    if cfg.exists():
        m = re.search(r"\baudio\s*:\s*['\"`]([^'\"`]+)['\"`]", cfg.read_text(encoding="utf8", errors="replace"))
        if m:
            return m.group(1)
    return None


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise FileNotFoundError("ffmpeg not found: run the prerequisites check (/api/doctor) or set FFMPEG_DIR")
    return exe


def post_filter(preset: str | None, fps: float) -> Callable[[bytes, float], bytes] | None:
    """CPU style post-filter (src/style_engines) as bytes -> bytes for one JPEG frame, or None for no preset."""
    if not preset:
        return None
    import io

    from PIL import Image

    from .style_engines import apply_frame, module_for
    module_for(preset)   # fail early on a typo, before any frame is rendered

    def run(jpeg: bytes, t: float) -> bytes:
        img = apply_frame(preset, Image.open(io.BytesIO(jpeg)).convert("RGB"), t=t, fps=fps)
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=95)
        return buf.getvalue()
    return run


def encode(project: str | os.PathLike, out: str = "out/video.mp4", fps: float = 24, audio: str | None = None,
           frames_dir: str = FRAMES_DIR, log: Callable[[str], None] = print, post: str | None = None) -> Path:
    """out/frames -> MP4 (libx264 CPU). `post`: a style preset id; frames are filtered into <frames_dir>_post first (originals stay)."""
    proj = Path(project).resolve()
    audio = audio or audio_from_config(proj)
    if audio and not (proj / audio).exists() and not Path(audio).exists():
        raise FileNotFoundError(f"audio file not found: {audio}")
    pf = post_filter(post, fps)
    if pf:
        src_dir, frames_dir = proj / frames_dir, frames_dir.rstrip("/\\") + "_post"
        (proj / frames_dir).mkdir(parents=True, exist_ok=True)
        done = 0
        for i, f in enumerate(sorted(src_dir.glob("*.jpg"))):
            (proj / frames_dir / f.name).write_bytes(pf(f.read_bytes(), i / fps))
            done += 1
        log(f"style post-filter '{post}' applied to {done} frames")
    n = len(list((proj / frames_dir).glob("*.jpg")))
    log(f"encoding {n} frames -> {out}" + (f" with {audio}" if audio else " - WARNING: no audio track (pass --audio or set PROJECT.audio)"))
    dst = proj / out
    dst.parent.mkdir(parents=True, exist_ok=True)
    cmd = [_ffmpeg(), "-y", "-loglevel", "error", "-stats", "-framerate", str(fps), "-i", str(proj / frames_dir / "f%05d.jpg")]
    if audio:
        cmd += ["-i", audio if Path(audio).exists() else str(proj / audio), "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "192k", "-shortest"]
    cmd += [*X264, *TV_RANGE, "-movflags", "+faststart", str(dst)]
    subprocess.run(cmd, check=True, cwd=proj)
    log(f"wrote {out}")
    return dst


def render_clip(r: Renderer, a: float | None, b: float | None, out: str, audio: str | None = None, post: str | None = None) -> Path:
    """Straight to MP4 through ffmpeg's image2pipe (one worker)."""
    page = r.open_page()
    length = r.length_of(page)
    a = 0.0 if a is None else a
    b = length if b is None else b
    audio = audio or page.evaluate("PROJECT.audio || ''", False)
    dst = r.project / out
    dst.parent.mkdir(parents=True, exist_ok=True)
    cmd = [_ffmpeg(), "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(r.fps), "-c:v", "mjpeg", "-i", "-"]
    if audio:
        cmd += ["-ss", str(a), "-t", str(b - a), "-i", audio, "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "192k", "-shortest"]
    cmd += [*X264, *TV_RANGE, "-movflags", "+faststart", str(dst)]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE, cwd=r.project)
    n = round((b - a) * r.fps)
    start = time.time()
    pf = post_filter(post, r.fps)
    try:
        assert ff.stdin
        for i in range(n):
            jpg = r.frame_of(page, a + i / r.fps, "image/jpeg", 0.93)
            ff.stdin.write(pf(jpg, a + i / r.fps) if pf else jpg)
            if i % 24 == 0 or i == n - 1:
                r.log(f"frame {i + 1}/{n}  {(time.time() - start) / (i + 1) * 1000:.0f} ms/frame")
    finally:
        if ff.stdin:
            ff.stdin.close()
        rc = ff.wait()
    if rc:
        raise RuntimeError(f"ffmpeg exited {rc}")
    r.log(f"wrote {out}")
    return dst


def render_png(r: Renderer, a: float | None, b: float | None, out: str, workers: int = DEFAULT_WORKERS) -> int:
    """PNG sequence (for GIFs): a loop's full cycle, or a:b."""
    probe = r.open_page()
    length = r.length_of(probe)
    probe.close()
    a = 0.0 if a is None else a
    b = length if b is None else b
    n = round((b - a) * r.fps)
    dst = r.project / out
    dst.mkdir(parents=True, exist_ok=True)
    lock = threading.Lock()
    nxt = [0]
    errors: list[BaseException] = []

    def work(w: int) -> None:
        try:
            page = r.open_page(f"#{w}")
            while True:
                with lock:
                    if nxt[0] >= n or errors:
                        return
                    i = nxt[0]
                    nxt[0] += 1
                (dst / f"f{i:04d}.png").write_bytes(r.frame_of(page, a + i / r.fps, "image/png"))
        except BaseException as e:  # noqa: BLE001
            errors.append(e)

    ts = [threading.Thread(target=work, args=(w,), daemon=True) for w in range(max(1, workers))]
    [t.start() for t in ts]
    [t.join() for t in ts]
    if errors:
        raise errors[0]
    r.log(f"{n} frames -> {out}")
    return n


# ---------------------------------------------------------------------------------------------------------------------
# HyperFrames snapshot (replaces `npx hyperframes snapshot`).
# ASSUMPTION (unverified against the npm runtime, which is not in this repo): a HyperFrames build is an index.html whose
# compositions register paused GSAP timelines at window.__timelines[<composition id>]; frames are produced by seeking every
# registered timeline to the requested time (no playback) and elements with class "clip" are visible only inside their
# [data-start, data-start + data-duration) window. If the page defines window.__hfSeek(t) it is used instead.
_SEEK_JS = """
(async (t) => {
  if (typeof window.__hfSeek === 'function') { await window.__hfSeek(t); return 'hook'; }
  const tls = window.__timelines || {};
  for (const k of Object.keys(tls)) { const tl = tls[k]; if (tl && tl.pause) { tl.pause(); tl.seek(t, false); } }
  for (const el of document.querySelectorAll('.clip[data-start]')) {
    const s = parseFloat(el.dataset.start || '0'), d = parseFloat(el.dataset.duration || 'Infinity');
    el.style.visibility = (t >= s && t < s + d) ? '' : 'hidden';
  }
  if (document.fonts && document.fonts.ready) await document.fonts.ready;
  await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
  return Object.keys(tls).length ? 'timelines' : 'none';
})
"""


def snapshot(build: str | os.PathLike, ts: list[float], outdir: str | os.PathLike, *, width: int | None = None,
             height: int | None = None, timeout: float = 60.0, chrome: str | None = None,
             log: Callable[[str], None] = print) -> list[str]:
    """Capture ``frame-NN.png`` for each time in ``ts`` from a HyperFrames build folder; returns the file paths in order."""
    root = Path(build).resolve()
    index = root / "index.html"
    if not index.is_file():
        raise FileNotFoundError(f"index.html not found in {root}")
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    with Browser(chrome, extra_args=CPU_GL_ARGS).start() as b:
        page = b.new_page("about:blank", width=width or 1920, height=height or 1080)
        page.on_console = lambda kind, text: log(f"[page] {text}") if kind in ("error", "pageerror") else None
        page.navigate(index.as_uri(), wait="networkidle0", timeout=timeout)
        if not (width and height):
            dim = page.evaluate("(() => { const r = document.querySelector('[data-composition-id]'); "
                                "return r ? [parseInt(r.dataset.width || r.offsetWidth), parseInt(r.dataset.height || r.offsetHeight)] : null; })()", False)
            if dim and dim[0] and dim[1]:
                page.set_viewport(dim[0], dim[1], 1.0)
        paths: list[str] = []
        for i, t in enumerate(ts):
            how = page.evaluate(f"({_SEEK_JS.strip()})({t!r})", True, timeout)
            if how == "none" and i == 0:
                log("warning: no window.__timelines registered; frames show the page as loaded")
            f = out / f"frame-{i:02d}.png"
            f.write_bytes(page.screenshot("png"))
            paths.append(str(f))
        return paths


# ---------------------------------------------------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    project = Path(args.get("project", ".")).resolve()
    fps = float(args.get("fps", 24))
    if args.get("encode"):
        encode(project, args.get("out", "out/video.mp4"), fps, args.get("audio"), post=args.get("post") or None)
        return 0
    if not any(args.get(k) for k in ("sheet", "strip", "stills", "png", "frames", "clip")):
        print("nothing to do: see the usage notes at the top of src/render.py")
        return 0
    bulk = bool(args.get("frames") or args.get("clip") or args.get("png"))
    pool = SlotPool(bulk)
    pool.take()
    try:
        os.chdir(project)
        with Renderer(project, fps=fps, chrome=args.get("chrome") or None, loop=args.get("loop") or None) as r:
            rng = span(args["range"]) if args.get("range") else (None, None)
            workers = int(args.get("workers", DEFAULT_WORKERS))
            if args.get("sheet") or args.get("strip"):
                out = Path(args.get("out", "out/sheet.jpg"))
                out.parent.mkdir(parents=True, exist_ok=True)
                if args.get("strip"):
                    a, b = span(args["strip"])
                    step = int(args.get("every") or max(1, round(fps / 12)))
                    ts = [i / fps for i in range(round(a * fps), round(b * fps) + 1, step)]
                else:
                    ts = times(args["sheet"])
                crop = times(args["crop"]) if args.get("crop") else None
                at = fields(args["crop-at"]) if args.get("crop-at") else None
                cols = int(args.get("cols") or (6 if args.get("strip") else 3))
                width = int(args.get("w") or (320 if args.get("strip") else 640))
                data, ms = r.sheet(ts, cols, width, crop, at)
                out.write_bytes(data)
                print(f"{out}  ({len(ts)} frames)  ms/frame: {' '.join(str(m) for m in ms)}")
            elif args.get("stills"):
                out = Path(args.get("out", "out/stills"))
                out.mkdir(parents=True, exist_ok=True)
                page = r.open_page()
                for s in times(args["stills"]):
                    t0 = time.time()
                    f = out / f"t{s:.2f}".replace(".", "_")
                    f = f.with_suffix(".png")
                    f.write_bytes(r.frame_of(page, s, "image/png"))
                    print(f"{f}  {(time.time() - t0) * 1000:.0f} ms")
            elif args.get("png"):
                render_png(r, *rng, args.get("out") or f"out/{'loop_' + args['loop'] if args.get('loop') else 'png'}", workers)
            elif args.get("frames"):
                render_frames(r, *rng, workers=workers, use_cache=not args.get("no-cache"))
            elif args.get("clip"):
                a, b = rng if rng != (None, None) else (span(args["clip"]) if isinstance(args["clip"], str) else (None, None))
                render_clip(r, a, b, args.get("out", "out/clip.mp4"), args.get("audio"), post=args.get("post") or None)
    except (BrowserNotFound, FileNotFoundError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    finally:
        pool.release()
    return 0


if __name__ == "__main__":
    sys.exit(main())
