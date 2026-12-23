#!/usr/bin/env python3
"""analyze.py — take a reference video (local file or URL) apart for style cloning.

    python analyze.py <file-or-url> --out <project>/analysis

Writes into --out:
    source.mp4        the input (downloaded with yt-dlp if a URL was given)
    proxy.mp4         the video cropped to the real picture (phone UI / letterbox removed) when a crop was needed
    audio.wav         mono audio, phase-safe and loudness-normalised (only if the input has sound)
    sheet_1fps.jpg    one frame per second, tiled — look at this first
    sheet_scenes.jpg  the middle frame of every detected shot
    report.json       everything measured: size, crop, shots, pacing, tempo, beats, audio health, best 30 s windows,
                      and peak_candidates (where the music builds and hits: the reference's likely goosebump moments)

Results are cached per input (URL, or file content) in ~/.reelmimic/cache/analysis/: the same reference is analysed once.

Lessons baked in (each one broke a real run):
    - phone screen recordings: the video is a strip in the middle of a UI → cropdetect, then analyse the proxy
    - stereo recordings with inverted phase cancel to silence when summed to mono → measure L, R and L+R separately
    - loudness: normalise the chosen channel so beat tracking sees the music, not the noise floor
"""
import argparse, hashlib, json, os, re, shutil, subprocess, sys, collections

ANALYZE_VERSION = 3   # bump when report.json gains fields, so cached analyses are redone
CACHE = os.path.join(os.path.expanduser("~"), ".reelreanimate", "cache", "analysis")

FROZEN = bool(getattr(sys, "frozen", False))
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


class AnalyzeError(Exception):
    """An expected failure with a message the user can act on (printed as one structured line, then exit code 2)."""
    def __init__(self, code, message, hint=""):
        super().__init__(message); self.code, self.hint = code, hint


def _bin_dirs():
    d = [os.environ.get("FFMPEG_DIR", "")]
    home = os.environ.get("REELREANIMATE_HOME") or (os.path.join(os.environ.get("LOCALAPPDATA", ""), "ReelReanimate") if os.name == "nt" else
                                                     os.path.join(os.path.expanduser("~"), ".local", "share", "ReelReanimate"))
    d += [os.path.join(home, "bin")]
    if FROZEN: d += [os.path.join(os.path.dirname(sys.executable), "bin")]
    return [x for x in d if x and os.path.isdir(x)]


def tool(name, env_var=None):
    """ffmpeg / ffprobe / yt-dlp: $FFMPEG_BINARY-style override, then PATH, then the app's bin folders."""
    cand = os.environ.get(env_var or "")
    if cand and os.path.isfile(cand): return cand
    exe = name + (".exe" if os.name == "nt" else "")
    found = shutil.which(name)
    if found: return found
    for d in _bin_dirs():
        p = os.path.join(d, exe)
        if os.path.isfile(p): return p
    return None


def need(name, env_var):
    p = tool(name, env_var)
    if not p:
        raise AnalyzeError("tool_missing", f"{name} was not found (looked at ${env_var}, PATH and {', '.join(_bin_dirs()) or 'the app bin folder'})",
                           "Open /api/doctor: the app downloads ffmpeg/ffprobe/yt-dlp on first start when it is online.")
    return p


FFMPEG = FFPROBE = None


def tools():
    global FFMPEG, FFPROBE
    FFMPEG, FFPROBE = need("ffmpeg", "FFMPEG_BINARY"), need("ffprobe", "FFPROBE_BINARY")


def ascii_path(p):
    """OpenCV cannot open non-ASCII paths on Windows: use the 8.3 short name, or a copy in an ASCII temp folder."""
    try:
        p.encode("ascii"); return p
    except UnicodeEncodeError:
        pass
    if os.name == "nt":
        try:
            import ctypes
            buf = ctypes.create_unicode_buffer(1024)
            if ctypes.windll.kernel32.GetShortPathNameW(os.path.abspath(p), buf, 1024):
                try: buf.value.encode("ascii"); return buf.value
                except UnicodeEncodeError: pass
        except Exception: pass
    import tempfile
    d = tempfile.mkdtemp(prefix="rr_", dir=os.environ.get("SYSTEMDRIVE", "C:") + os.sep if os.name == "nt" else None)
    dst = os.path.join(d, "v" + os.path.splitext(p)[1]); shutil.copyfile(p, dst); return dst


def open_video(path):
    import cv2
    cap = cv2.VideoCapture(ascii_path(path))
    if not cap.isOpened():
        raise AnalyzeError("video_unreadable", f"OpenCV could not open {path}", "The file may be corrupt or use a codec OpenCV lacks: re-encode it with `ffmpeg -i in.mkv -c:v libx264 out.mp4`.")
    return cap


def run(cmd, **kw):
    cmd = [FFMPEG if c == "ffmpeg" and FFMPEG else FFPROBE if c == "ffprobe" and FFPROBE else c for c in cmd[:1]] + list(cmd[1:])
    try:
        return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", **kw)
    except OSError as e:
        raise AnalyzeError("spawn_failed", f"could not start {cmd[0]}: {e}", "Check /api/doctor.")


def probe(path):
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height,r_frame_rate,channels",
             "-of", "json", path])
    try:
        j = json.loads(r.stdout)
        dur = float(j["format"]["duration"])
    except (ValueError, KeyError):
        raise AnalyzeError("probe_failed", f"ffprobe could not read {path} (exit {r.returncode})", (r.stderr or "")[-600:].strip() or "not a media file?")
    if dur <= 0:
        raise AnalyzeError("empty_video", f"{path} has zero duration", "Pick a clip that is at least a second long.")
    v = next((s for s in j["streams"] if s["codec_type"] == "video"), None)
    a = next((s for s in j["streams"] if s["codec_type"] == "audio"), None)
    fps = None
    if v and v.get("r_frame_rate") and v["r_frame_rate"] != "0/0":
        n, d = v["r_frame_rate"].split("/"); fps = round(float(n) / float(d), 3)
    return {"duration": dur, "width": v and v["width"], "height": v and v["height"], "fps": fps,
            "has_audio": a is not None, "channels": a and a.get("channels")}


def fetch(src, out):
    if os.path.isfile(src):
        dst = os.path.join(out, "source" + os.path.splitext(src)[1].lower())
        shutil.copyfile(src, dst); return dst
    # a URL: yt-dlp (the user is responsible for having the right to use the material)
    tmpl = os.path.join(out, "source.%(ext)s")
    yt = tool("yt-dlp", "YTDLP_BINARY")
    if yt: base = [yt]
    elif not FROZEN:
        try:
            import yt_dlp  # noqa: F401
            base = [sys.executable, "-m", "yt_dlp"]
        except ImportError: base = None
    else: base = None
    if not base:
        raise AnalyzeError("tool_missing", "yt-dlp was not found, so the link cannot be downloaded", "Open /api/doctor (the app downloads yt-dlp on first start when online) or upload the video file instead.")
    r = run([*base, "-f", "bv*[height<=720]+ba/b[height<=720]/b", "--merge-output-format", "mp4", "--ffmpeg-location", os.path.dirname(FFMPEG),
             "-o", tmpl, "--no-playlist", src])
    if r.returncode:
        raise AnalyzeError("download_failed", f"yt-dlp failed (exit {r.returncode}) for {src}", (r.stderr or r.stdout)[-1500:].strip())
    for f in os.listdir(out):
        if f.startswith("source."): return os.path.join(out, f)
    raise AnalyzeError("download_failed", "yt-dlp finished but produced no file", (r.stdout or "")[-800:])


def detect_crop(path, dur, w, h):
    """Most common cropdetect box over the whole video; None if the picture already fills the frame."""
    r = run(["ffmpeg", "-hide_banner", "-i", path, "-t", str(min(dur, 60)), "-vf", "fps=2,cropdetect=limit=24:round=2:reset=1",
             "-f", "null", "-"])
    boxes = collections.Counter(re.findall(r"crop=(\d+:\d+:\d+:\d+)", r.stderr))
    if not boxes: return None
    cw, ch, cx, cy = map(int, boxes.most_common(1)[0][0].split(":"))
    if cw * ch > .85 * w * h: return None
    return {"w": cw, "h": ch, "x": cx, "y": cy, "note": "picture is a strip inside a larger frame (screen recording / letterbox)"}


def ui_strip_crop(path, dur, w, h):
    """Phone screen recordings put the video between two busy UI bands that cropdetect can't see through (they aren't
    black). Find the band of rows whose content changes most over time: that's the playing video."""
    try:
        import numpy as np, cv2
    except ImportError:
        return None
    cap = open_video(path); frames = []
    for k in range(12):
        cap.set(cv2.CAP_PROP_POS_MSEC, (k + .5) / 12 * dur * 1000)
        ok, f = cap.read()
        if ok: frames.append(cv2.cvtColor(cv2.resize(f, (w // 4, h // 4)), cv2.COLOR_BGR2GRAY).astype("float32"))
    cap.release()
    if len(frames) < 4: return None
    var = np.stack(frames).std(axis=0).mean(axis=1)            # temporal change per row
    rows = np.where(var > max(6.0, var.max() * .35))[0]
    if not len(rows): return None
    # the longest run of consecutive active rows
    runs, start = [], rows[0]
    for a, b in zip(rows, rows[1:]):
        if b != a + 1: runs.append((start, a)); start = b
    runs.append((start, rows[-1]))
    y0, y1 = max(runs, key=lambda r: r[1] - r[0])
    y0, y1 = int(y0 * 4), int((y1 + 1) * 4)
    if (y1 - y0) > .85 * h or (y1 - y0) < .15 * h: return None
    return {"w": w, "h": (y1 - y0) // 2 * 2, "x": 0, "y": y0, "note": "moving picture band between static UI (phone screen recording)"}


def make_proxy(path, crop, out):
    """Analysis copy: cropped to the picture (if needed) and with a keyframe every 12 frames, so the hundreds of random
    seeks in shot_details() decode a few frames instead of up to 8 s of video each (same pixels, ~2x faster analysis)."""
    dst = os.path.join(out, "proxy.mp4")
    vf = ["-vf", f"crop={crop['w']}:{crop['h']}:{crop['x']}:{crop['y']}"] if crop else []
    run(["ffmpeg", "-v", "error", "-y", "-i", path, *vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-g", "12", "-an", dst])
    return dst


def shots_fallback(path, dur):
    """No PySceneDetect in the exe: cut where the colour histogram jumps between frames sampled at 8 fps."""
    import cv2, numpy as np
    cap = open_video(path); fps = 8.0; prev = None; cuts = [0.0]; n = int(dur * fps)
    for k in range(n):
        cap.set(cv2.CAP_PROP_POS_MSEC, k / fps * 1000); ok, f = cap.read()
        if not ok: continue
        h = cv2.calcHist([cv2.resize(f, (64, 36))], [0, 1, 2], None, [8, 8, 8], [0, 256] * 3).flatten(); h /= (h.sum() + 1e-9)
        if prev is not None and 0.5 * np.abs(h - prev).sum() > 0.45 and k / fps - cuts[-1] > 0.3: cuts.append(k / fps)
        prev = h
    cap.release()
    cuts.append(dur)
    return [[round(a, 3), round(b, 3)] for a, b in zip(cuts, cuts[1:])]


def shots(path, dur=None):
    """Always at least one shot spanning the clip (a static or very short clip has no cuts)."""
    try:
        from scenedetect import detect, ContentDetector
        lst = detect(ascii_path(path), ContentDetector(threshold=22))
        sec = lambda x: x.seconds if hasattr(type(x), "seconds") else x.get_seconds()
        out = [[round(sec(a), 3), round(sec(b), 3)] for a, b in lst]
    except ImportError:
        out = shots_fallback(path, dur) if dur else []
    except Exception as e:
        print("shots   scene detection failed, using the fallback:", e, file=sys.stderr)
        out = shots_fallback(path, dur) if dur else []
    if not out and dur: out = [[0.0, round(dur, 3)]]
    return out


def sheets(path, dur, cuts, out):
    n = max(1, int(min(dur, 64))); cols = 8; rows = max(1, -(-n // cols))
    run(["ffmpeg", "-v", "error", "-y", "-i", path, "-vf", f"fps={n / dur:.5f},scale=300:-2,tile={cols}x{rows}", "-frames:v", "1",
         os.path.join(out, "sheet_1fps.jpg")])
    if cuts:
        try:
            import cv2, numpy as np
        except ImportError:
            return
        step = max(1, len(cuts) // 48); mids = [(a + b) / 2 for a, b in cuts][::step][:48]
        cap = open_video(path); tiles = []
        for m in mids:
            cap.set(cv2.CAP_PROP_POS_MSEC, m * 1000); ok, f = cap.read()
            if ok:
                f = cv2.resize(f, (300, round(300 * f.shape[0] / f.shape[1])))
                cv2.putText(f, f"{m:.1f}s", (6, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 3); cv2.putText(f, f"{m:.1f}s", (6, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1)
                tiles.append(f)
        cap.release()
        if tiles:
            h = tiles[0].shape[0]; tiles = [t if t.shape[0] == h else cv2.resize(t, (300, h)) for t in tiles]
            while len(tiles) % 8: tiles.append(np.zeros_like(tiles[0]))
            grid = np.vstack([np.hstack(tiles[r:r + 8]) for r in range(0, len(tiles), 8)])
            cv2.imwrite(os.path.join(out, "sheet_scenes.jpg"), grid, [cv2.IMWRITE_JPEG_QUALITY, 85])


def shot_details(path, cuts, dur):
    """Same as _shot_details_part over all shots, split across processes (seeking a long video is the slow part)."""
    spans = cuts or [[0.0, dur]]
    n = 1 if FROZEN else min(8, max(1, (os.cpu_count() or 2) - 1), max(1, len(spans) // 12))   # a pool cannot import __main__ under runpy
    if n <= 1: return _shot_details_part(path, spans, 0)
    from concurrent.futures import ProcessPoolExecutor
    size = -(-len(spans) // n); parts = [(path, spans[k:k + size], k) for k in range(0, len(spans), size)]
    with ProcessPoolExecutor(len(parts)) as ex:
        res = list(ex.map(_shot_details_star, parts))
    return [x for part in res for x in part]


def _shot_details_star(args): return _shot_details_part(*args)


def _shot_details_part(path, spans, offset):
    """Per shot: camera motion (optical flow → push/pull/pan/tilt/rotate/static + speed) and look (brightness, contrast,
    dark ratio, colourfulness, dominant colours). These numbers let the plan and the review match the reference shot by shot."""
    try:
        import numpy as np, cv2
    except ImportError:
        return []
    cap = open_video(path); out = []
    for i, (a, b) in enumerate(spans, offset):
        n = max(3, min(10, int((b - a) * 5))); ts = [a + (b - a) * (k + .5) / n for k in range(n)]
        grays, looks = [], []
        for t in ts:
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000); ok, f = cap.read()
            if not ok: continue
            sm = cv2.resize(f, (320, round(320 * f.shape[0] / f.shape[1])))
            grays.append(cv2.cvtColor(sm, cv2.COLOR_BGR2GRAY)); looks.append(sm)
        if len(grays) < 2: continue
        H_, W_ = grays[0].shape; yy, xx = np.mgrid[0:H_, 0:W_]; xc, yc = xx - W_ / 2, yy - H_ / 2
        tx = ty = zoom = rot = 0.0
        for g0, g1 in zip(grays, grays[1:]):
            fl = cv2.calcOpticalFlowFarneback(g0, g1, None, .5, 3, 21, 3, 5, 1.2, 0)
            u, v = fl[..., 0], fl[..., 1]
            # only textured pixels carry motion information (black stages and static UI bars would pull the median to 0)
            gx = cv2.Sobel(g0, cv2.CV_32F, 1, 0); gy = cv2.Sobel(g0, cv2.CV_32F, 0, 1)
            tex = np.hypot(gx, gy) > 40
            tex[: max(1, H_ // 25)] = False   # ignore a thin top strip (browser tab bars in screen recordings)
            if tex.sum() < 200: continue
            uu, vv, xx_, yy_ = u[tex], v[tex], xc[tex], yc[tex]
            tx += float(np.median(uu)); ty += float(np.median(vv))
            r2 = xx_ ** 2 + yy_ ** 2 + 1e-6
            zoom += float(np.median((uu * xx_ + vv * yy_) / r2)); rot += float(np.median((vv * xx_ - uu * yy_) / r2))
        span = ts[-1] - ts[0] or 1
        mv = {"pan_x": round(tx / W_ / span, 4), "tilt_y": round(ty / H_ / span, 4), "zoom": round(zoom / span, 4), "rotate": round(rot / span, 4)}
        kind = []
        if abs(mv["zoom"]) > 0.006: kind.append("push_in" if mv["zoom"] > 0 else "pull_out")
        if abs(mv["pan_x"]) > 0.008: kind.append("move_left" if mv["pan_x"] > 0 else "move_right")   # content moves right → camera moves left
        if abs(mv["tilt_y"]) > 0.008: kind.append("move_up" if mv["tilt_y"] > 0 else "move_down")
        if abs(mv["rotate"]) > 0.01: kind.append("roll/orbit")
        mv["kind"] = kind or ["static"]
        mv["speed"] = round(max(abs(mv["pan_x"]), abs(mv["tilt_y"]), abs(mv["zoom"]), abs(mv["rotate"])), 3)
        mv["pace"] = "still" if mv["speed"] < 0.006 else "slow" if mv["speed"] < 0.04 else "medium" if mv["speed"] < 0.12 else "fast"
        px = np.concatenate([l.reshape(-1, 3) for l in looks]).astype(np.float32)
        lum = (0.114 * px[:, 0] + 0.587 * px[:, 1] + 0.299 * px[:, 2]) / 255
        rg = px[:, 2] - px[:, 1]; yb = 0.5 * (px[:, 2] + px[:, 1]) - px[:, 0]
        colorful = float(np.sqrt(rg.std() ** 2 + yb.std() ** 2) + 0.3 * np.sqrt(rg.mean() ** 2 + yb.mean() ** 2)) / 255
        sample = px[:: max(1, len(px) // 4000)]
        crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0)
        _, lab, cen = cv2.kmeans(sample, 4, None, crit, 2, cv2.KMEANS_PP_CENTERS)
        order = np.argsort(-np.bincount(lab.ravel(), minlength=4))
        dom = [f"#{int(cen[k][2]):02X}{int(cen[k][1]):02X}{int(cen[k][0]):02X}" for k in order]
        out.append({"shot": i + 1, "start": round(a, 2), "end": round(b, 2), "camera": mv,
                    "look": {"brightness": round(float(lum.mean()), 3), "contrast": round(float(lum.std()), 3),
                             "dark_ratio": round(float((lum < 0.08).mean()), 3), "colourfulness": round(colorful, 3), "dominant": dom}})
    cap.release()
    return out


def fallback_grid(dur, bpm=120.0):
    """No usable audio: a steady beat grid the plan can still cut to (the music, if any, comes from the user later)."""
    step = 60.0 / bpm
    return {"bpm": bpm, "beat_seconds": round(step, 4), "beats": [round(i * step, 3) for i in range(int(dur / step) + 1)],
            "note": "assumed grid, not measured from audio"}


def audio_safe(path, info, out):
    """audio() must never take the whole analysis down: report why and hand back a fallback grid instead."""
    try:
        res = audio(path, info, out)
    except Exception as e:
        import traceback
        print("audio   analysis failed, continuing without it:\n" + traceback.format_exc(limit=4), file=sys.stderr)
        res = {"present": bool(info["has_audio"]), "silent": False, "error": f"{type(e).__name__}: {e}"}
    if not res.get("present") or res.get("silent") or res.get("error"):
        res["fallback"] = fallback_grid(info["duration"])
    return res


try:
    import librosa
except ImportError:   # the exe: librosa (numba) is not bundled
    import audio_dsp as librosa


def audio(path, info, out):
    """Pick a phase-safe channel mix, normalise, then measure tempo, beats and the densest 30 s windows."""
    if not info["has_audio"]: return {"present": False}
    import numpy as np
    raw = os.path.join(out, "_stereo.wav")
    run(["ffmpeg", "-v", "error", "-y", "-i", path, "-vn", "-ac", "2", "-ar", "22050", raw])
    y, sr = librosa.load(raw, sr=22050, mono=False)
    if y.ndim == 1: y = np.stack([y, y])
    db = lambda x: float(20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-12))
    left, right, mono = db(y[0]), db(y[1]), db((y[0] + y[1]) / 2)
    phase_inverted = mono < max(left, right) - 10
    mix = "pan=mono|c0=c0" if phase_inverted else "pan=mono|c0=0.5*c0+0.5*c1"
    wav = os.path.join(out, "audio.wav")
    run(["ffmpeg", "-v", "error", "-y", "-i", path, "-vn", "-af", f"{mix},loudnorm=I=-14:TP=-1.5", "-ar", "44100", wav])
    os.remove(raw)
    y, sr = librosa.load(wav, sr=22050, mono=True)
    level = db(y)
    if level < -45:
        return {"present": True, "silent": True, "levels_db": {"L": left, "R": right, "mono": mono}, "phase_inverted": phase_inverted,
                "note": "no usable sound: ask the user to re-record with system audio on, or to supply the audio file"}
    tempo, beats = librosa.beat.beat_track(y=y, sr=sr, units="time")
    tempo = float(np.atleast_1d(tempo)[0])
    ibi = np.diff(beats); bpm = float(60 / np.median(ibi)) if len(ibi) else tempo
    on = librosa.onset.onset_strength(y=y, sr=sr); ot = librosa.times_like(on, sr=sr)
    win, dur = 30.0, len(y) / sr
    cands = []
    for i in range(0, len(beats), 4):
        s = beats[i]
        if s + win > dur: break
        cands.append((float(on[(ot >= s) & (ot < s + win)].mean()), float(s)))
    cands.sort(reverse=True)
    # noise floor: the quietest 10th percentile of 0.5 s windows
    hop = sr // 2; w = [db(y[i:i + hop]) for i in range(0, len(y) - hop, hop)]
    peaks = peak_candidates(y, sr, beats)
    return {"present": True, "silent": False, "levels_db": {"L": round(left, 1), "R": round(right, 1), "mono": round(mono, 1)},
            "phase_inverted": bool(phase_inverted), "noise_floor_db": round(float(np.percentile(w, 10)), 1) if w else None,
            "bpm": round(bpm, 2), "beat_seconds": round(60 / bpm, 4), "first_beat": round(float(beats[0]), 3) if len(beats) else None,
            "beats": [round(float(b), 3) for b in beats],
            "best_30s_starts": [{"start": round(s, 2), "density": round(m, 3)} for m, s in cands[:5]],
            "peak_candidates": peaks,
            "quality_warning": ("mono only (phase-inverted stereo)" if phase_inverted else None)}


def peak_candidates(y, sr, beats, n=3):
    """Where the music builds and then hits: the moments a reference spends its biggest visual on. Three curves in
    0.25 s steps (loudness, onset strength, spectral fullness), each z-scored and summed, because mastered pop is
    loudness-flat and only gets fuller and busier at a chorus. A candidate is the sharpest rise from the 2 s before to
    the 1 s after, scored higher when a quieter stretch (the held breath) sits right before it; snapped to the nearest
    beat. Numbers only point: the director confirms by looking at the frames."""
    import numpy as np
    hop = sr // 4
    rms = librosa.feature.rms(y=y, frame_length=hop * 2, hop_length=hop)[0]
    onset = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop)
    bw = librosa.feature.spectral_bandwidth(y=y, sr=sr, hop_length=hop)[0]
    m = min(len(rms), len(onset), len(bw))
    if m < 24: return []
    z = lambda v: (v - v.mean()) / (v.std() + 1e-9)
    cur = z(20 * np.log10(rms[:m] + 1e-9)) + z(onset[:m]) + z(bw[:m])
    sm = np.convolve(cur, np.ones(4) / 4, mode="same")
    out = []
    for i in range(8, m - 4):
        before, after = sm[i - 8:i].mean(), sm[i:i + 4].mean()
        rise = after - before
        if rise < 0.8: continue
        dip = float(sm[i - 8:i].min())
        out.append((rise + 0.5 * max(0.0, before - dip) + 0.3 * after, i * 0.25, rise, after))
    out.sort(reverse=True)
    picked = []
    for _score, t, rise, after in out:
        if len(beats): t = float(beats[np.argmin(np.abs(np.asarray(beats) - t))])
        if any(abs(t - p["t"]) < 6 for p in picked): continue
        picked.append({"t": round(t, 2), "rise": round(float(rise), 2), "level_after": round(float(after), 2),
                       "kind": "drop" if rise >= 2.5 else "lift"})
        if len(picked) >= n: break
    return sorted(picked, key=lambda p: p["t"])


def flashes(path, dur):
    """Frames much brighter than the frames around them (white flash / impact frames) and the busiest cut stretch:
    references often mark their hit with a flash. 6 fps luminance, 64 px wide."""
    import numpy as np
    r = subprocess.run([FFMPEG or "ffmpeg", "-v", "error", "-i", path, "-vf", "fps=6,scale=64:36,format=gray", "-f", "rawvideo", "-"],
                       capture_output=True)
    a = np.frombuffer(r.stdout, np.uint8)
    if not len(a): return []
    lum = a[: len(a) // (64 * 36) * 64 * 36].reshape(-1, 64 * 36).mean(1) / 255
    out = []
    for i in range(2, len(lum) - 2):
        ctx = np.r_[lum[i - 2:i], lum[i + 1:i + 3]]
        if lum[i] > 0.75 and lum[i] - ctx.min() > 0.3:
            t = round(i / 6, 2)
            if not out or t - out[-1] > 1: out.append(t)
    return out


def fingerprint(out, rep):
    """Style Fingerprint (perception/, docs/COMPILER.md): camera trajectories with fitted eases, tension and its peaks,
    cut/beat phase, cadence. Written to fingerprint.json + fingerprint.png; the report keeps a summary."""
    try:
        from perception import plot
        from perception.cli import reference, _save
        fp = reference(out, rep)
    except Exception as e:   # never lose the rest of the analysis over it
        print("fingerprint skipped:", e)
        return None
    _save(fp, os.path.join(out, "fingerprint.json"))
    plot.single(fp, os.path.join(out, "fingerprint.png"))
    r = fp["rhythm"]
    return {"file": "fingerprint.json", "cadence": fp["cadence"], "peaks": fp["peaks"], "static_overlay": fp["static_overlay"],
            "rhythm": {k: r[k] for k in ("on_beat_ratio", "mean_offset_frames", "phase_mean", "phase_R", "cuts_per_beat") if k in r}}


def cache_key(src):
    """URL → the URL; local file → its size plus the first and last 4 MB (the same file copied into another project hits)."""
    h = hashlib.sha1(f"v{ANALYZE_VERSION}|".encode())
    if os.path.isfile(src):
        size = os.path.getsize(src); h.update(str(size).encode())
        with open(src, "rb") as f:
            h.update(f.read(4 << 20))
            if size > 8 << 20: f.seek(-(4 << 20), 2); h.update(f.read())
    else:
        h.update(src.strip().encode())
    return h.hexdigest()[:16]


def summary(rep, out):
    info, crop, au = rep["video"], rep["crop"], rep["audio"]
    print(f"video   {info['width']}x{info['height']} {info['fps']}fps {info['duration']:.1f}s" + (f"  crop → {crop['w']}x{crop['h']} ({crop['note']})" if crop else ""))
    print(f"shots   {rep['pacing']}")
    if rep.get("look_summary"): print(f"look    {rep['look_summary']}")
    if au.get("present") and not au.get("silent"):
        print(f"audio   {au['bpm']} bpm, first beat {au['first_beat']}s, noise floor {au['noise_floor_db']} dB, phase_inverted={au['phase_inverted']}")
        print(f"best 30s windows: {[c['start'] for c in au['best_30s_starts']]}")
        print(f"peak candidates (build → hit): {[(p['t'], p['kind']) for p in au.get('peak_candidates', [])]}")
    fp = rep.get("fingerprint")
    if fp:
        print(f"motion  {fp['cadence'].get('label', '?')} ({fp['cadence'].get('drawings_per_second', '?')} drawings/s), tension peaks at {[p['t'] for p in fp['peaks']]}")
    if rep.get("flashes"): print(f"flash frames: {rep['flashes']}")
    if au.get("silent"): print("audio   SILENT —", au["note"])
    elif not au.get("present"): print("audio   none")
    print("wrote", os.path.join(out, "report.json"))


def main():
    tools()
    ap = argparse.ArgumentParser()
    ap.add_argument("src"); ap.add_argument("--out", required=True)
    ap.add_argument("--no-cache", action="store_true")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    key = cache_key(a.src); cdir = os.path.join(CACHE, key)
    if not a.no_cache and os.path.isfile(os.path.join(cdir, "report.json")):
        shutil.copytree(cdir, a.out, dirs_exist_ok=True)
        with open(os.path.join(a.out, "report.json"), encoding="utf-8") as f: rep = json.load(f)
        print(f"cache   same reference analysed before ({key}): reused")
        summary(rep, a.out); return
    src = fetch(a.src, a.out)
    info = probe(src)
    crop = None
    if info["width"]:
        crop = detect_crop(src, info["duration"], info["width"], info["height"]) or ui_strip_crop(src, info["duration"], info["width"], info["height"])
    vid = make_proxy(src, crop, a.out) if crop or info["duration"] > 120 else src
    from concurrent.futures import ThreadPoolExecutor
    pool = ThreadPoolExecutor(1); aud = pool.submit(audio_safe, src, info, a.out)   # audio (librosa) in parallel with the video work
    cuts = shots(vid, info["duration"]) if info["width"] else []
    lens = [b - a_ for a_, b in cuts]
    if info["width"]: sheets(vid, info["duration"], cuts, a.out)
    rep = {"source": os.path.basename(src), "input": a.src, "video": info, "crop": crop, "analysed": os.path.basename(vid),
           "shots": cuts, "pacing": {"count": len(cuts), "mean_shot_s": round(sum(lens) / len(lens), 2) if lens else None,
                                     "shortest_s": round(min(lens), 2) if lens else None, "longest_s": round(max(lens), 2) if lens else None},
           "audio": aud.result(), "diag": {"frozen": FROZEN, "ffmpeg": FFMPEG, "ffprobe": FFPROBE, "librosa": getattr(librosa, "__name__", "?")},
           "shot_details": shot_details(vid, cuts, info["duration"]) if info["width"] else []}
    if info["width"]: rep["flashes"] = flashes(vid, info["duration"])
    sd = rep["shot_details"]
    if sd:
        dark = sum(1 for x in sd if x["look"]["dark_ratio"] > 0.5) / len(sd)
        moving = sum(1 for x in sd if x["camera"]["kind"] != ["static"]) / len(sd)
        rep["look_summary"] = {"low_key_shots": round(dark, 2), "moving_camera_shots": round(moving, 2),
                               "mean_brightness": round(sum(x["look"]["brightness"] for x in sd) / len(sd), 3),
                               "camera_kinds": sorted({k for x in sd for k in x["camera"]["kind"]})}
    if rep["audio"].get("bpm") and lens:
        rep["pacing"]["mean_shot_beats"] = round(rep["pacing"]["mean_shot_s"] / rep["audio"]["beat_seconds"], 1)
    if info["width"]:
        rep["fingerprint"] = fingerprint(a.out, rep)
    with open(os.path.join(a.out, "report.json"), "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1)
    try:   # cache the whole analysis folder (the agents later read source/proxy from it too)
        shutil.copytree(a.out, cdir, dirs_exist_ok=True, ignore=shutil.ignore_patterns("STYLE.md", "route.json", "proposed_style_*", "song", "lyrics"))
    except OSError as e:
        print("cache   not written:", e)
    summary(rep, a.out)


def _fail(code, message, hint="", tb=None):
    """One machine-readable line (the server stores it) then the human text. Exit code 2 = expected failure, 1 = bug."""
    print("ANALYZE_ERROR " + json.dumps({"code": code, "message": message, "hint": hint}, ensure_ascii=False), file=sys.stderr)
    print(f"analyze.py: {message}" + (f"\n  hint: {hint}" if hint else ""), file=sys.stderr)
    if tb: print(tb, file=sys.stderr)


if __name__ == "__main__":
    try:
        main()
    except AnalyzeError as e:
        _fail(e.code, str(e), e.hint); sys.exit(2)
    except SystemExit:
        raise
    except Exception as e:
        import traceback
        _fail("unexpected", f"{type(e).__name__}: {e}", "This is a bug: paste the log to the developers.", traceback.format_exc()); sys.exit(1)
