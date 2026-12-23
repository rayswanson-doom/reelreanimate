"""ReelReanimate server: REST + SSE over the job machine in jobs.py, the project files, and the prebuilt static UI.

    python -m src.app            -> http://127.0.0.1:4318      (launcher.py starts this and opens the browser)
"""
from __future__ import annotations

import asyncio
import json
import os
import random
import re
import shutil
import string
import sys
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from . import jobs as J
from . import runtime_bootstrap, style_presets
from .agents import create_agent_cache
from .inputs import align_if_ready_with_notice, open_inputs, provide_input, save_lyrics, unwaive, waive
from .paths import PROJECTS, VERSION, web_dir
from .runner import Busy
from .store import CONFIG, bus, dir_of, jpath, load, touch

HOST = "127.0.0.1"
PORT = int(os.environ.get("PORT") or 4318)
BUSY_MSG = "The agent is working; wait for this turn to finish."
agent_status = create_agent_cache()
_tasks: set[asyncio.Task] = set()   # fire-and-forget flows: keep a reference so they are not garbage collected


def spawn(coro: Any) -> None:
    """Run a flow in the background; a failure is logged, never raised into the request that started it."""
    async def guarded() -> None:
        try:
            await coro
        except Busy:
            pass
        except Exception as e:  # noqa: BLE001
            print("flow error:", repr(e), file=sys.stderr)
    t = asyncio.ensure_future(guarded())
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)


def err(msg: str, status: int = 400, **extra: Any) -> JSONResponse:
    return JSONResponse({"error": msg, **extra}, status_code=status)


def slug() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d") + "-" + "".join(random.choices(string.ascii_lowercase + string.digits, k=5))


def safe_name(n: str) -> str:
    return re.sub(r'[\\/:*?"<>|]+', "_", n)[:120] or "file"


def is_url(s: str | None) -> bool:
    return bool(re.match(r"^https?://\S+$", (s or "").strip(), re.I))


def exists(job_id: str) -> bool:
    return bool(re.match(r"^[\w-]+$", job_id)) and jpath(job_id).exists()


async def save_upload(f: UploadFile, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "wb") as out:
        while chunk := await f.read(1024 * 1024):
            await asyncio.get_running_loop().run_in_executor(None, out.write, chunk)


@asynccontextmanager
async def lifespan(app: FastAPI):
    PROJECTS.mkdir(parents=True, exist_ok=True)
    runtime_bootstrap.start_background()   # ffmpeg / yt-dlp download happens in a thread; /api/doctor shows progress
    cut = J.recover_orphans()
    if cut and os.environ.get("AUTO_RESUME") != "0":
        print(f"Resuming {len(cut)} interrupted job(s): {', '.join(cut)}")
        J.auto_resume(cut)
    yield
    J.stop_all()


app = FastAPI(title="ReelReanimate", version=VERSION, lifespan=lifespan)


# answers as soon as the server is listening: launcher.py polls it before opening the browser
@app.get("/api/health")
async def health() -> dict:
    return {"ok": True, "version": VERSION}


@app.get("/api/agents")
async def agents(refresh: str | None = None) -> dict:
    return await agent_status(refresh == "1")


@app.get("/api/doctor")
async def doctor(refresh: str | None = None) -> dict:
    return await runtime_bootstrap.doctor(refresh == "1")


@app.get("/api/style-presets")
async def style_preset_list() -> list:
    return style_presets.all_presets()


@app.get("/api/config")
async def config() -> dict:
    return CONFIG


@app.get("/api/projects")
async def projects() -> list:
    return J.list_jobs()


@app.post("/api/projects")
async def create_project(request: Request, reference: UploadFile | None = File(None), inputs: list[UploadFile] = File(default=[]),
                         url: str = Form(""), brief: str = Form(""), agent: str = Form("claude"), title: str | None = Form(None),
                         lang: str = Form("en"), quality: str = Form(""), style_preset: str = Form("")):
    form = await request.form()
    ref = reference if reference is not None and getattr(reference, "filename", "") else None
    if not ref and not is_url(url):
        return err("Upload a reference video or paste a video link.")
    if ref and not J.is_video_name(ref.filename):
        return err(f"That does not look like a video file. Upload one of: {' '.join(J.REFERENCE_EXTS)}")
    if agent not in ("claude", "codex"):
        return err("agent must be claude or codex")
    if style_preset and not style_presets.get(style_preset):
        return err("unknown style preset: " + style_preset)
    try:
        from .store import clean_rounds
        settings = {k: v for k, v in clean_rounds({k: form.get(k) for k in J.ROUND_KEYS}).items() if v is not None}
    except ValueError as e:
        return err(str(e))
    q = quality if quality in ("fast", "standard", "fine") else None
    job_id = slug()
    kw: dict[str, Any] = {"quality": q} if q else {}
    suffix = Path(ref.filename).suffix.lower() if ref else ""
    job = J.create_job(id=job_id, title=J.project_title(title, brief, lang), agent=agent, brief=brief, lang=lang if lang in ("en", "zh-TW", "zh-CN") else "en",
                       settings=settings, style_preset=style_preset or None, reference={"type": "file", "src": "inputs/reference" + (suffix or ".mp4")} if ref else {"type": "url", "src": url.strip()}, **kw)
    d = dir_of(job_id)
    if ref:
        await save_upload(ref, d / job["reference"]["src"])
    for f in inputs:
        if getattr(f, "filename", ""):
            await save_upload(f, d / "inputs" / safe_name(f.filename))
    spawn(J.start(job_id))
    return {"id": job_id}


@app.get("/api/projects/{job_id}")
async def project(job_id: str):
    if not exists(job_id):
        return err("no such project", 404)
    return J.snapshot(job_id)


@app.post("/api/projects/{job_id}/inputs")
async def add_inputs(job_id: str, request: Request, inputs: list[UploadFile] = File(default=[])):
    if not exists(job_id):
        return err("no such project", 404)
    q = request.query_params
    attach, target = q.get("to") == "attachments", q.get("for")
    sub = "inputs/attachments" if attach else "inputs"
    saved = []
    for f in inputs:
        name = (f"{int(datetime.now().timestamp() * 1000):x}_" if attach else "") + safe_name(f.filename or "file")
        await save_upload(f, dir_of(job_id) / sub / name)
        saved.append(f"{sub}/{name}")
    if not attach and target:
        provide_input(job_id, target, saved)   # these files answer that required item (lyrics text/timing handled there)
    elif not attach:
        spawn(align_if_ready_with_notice(job_id))
    touch(job_id)
    return {**J.snapshot(job_id), "saved": saved}


async def body_of(request: Request) -> dict:
    try:
        b = await request.json()
        return b if isinstance(b, dict) else {}
    except ValueError:
        return {}


def act(fn, *, needs_text: bool = False):
    """Start a user action as the project's flow. 409 while another flow runs (notes before the plan exists are allowed)."""
    async def handler(job_id: str, request: Request):
        if not exists(job_id):
            return err("no such project", 404)
        b = await body_of(request)
        if J.busy(job_id) and not (fn is J.message and load(job_id)["stage"] in J.PRE_PLAN):
            return err(BUSY_MSG, 409)
        coro = fn(job_id, b.get("text"), b.get("meta") or {}) if needs_text else fn(job_id)
        spawn(coro)
        return {"ok": True}
    return handler


@app.post("/api/projects/{job_id}/message")
async def message(job_id: str, request: Request):
    if not exists(job_id):
        return err("no such project", 404)
    b = await body_of(request)
    text = (b.get("text") or "").strip()
    meta = b.get("meta") or {}
    if not text and not (meta.get("attachments") or []):
        return err("empty")
    if J.busy(job_id) and load(job_id)["stage"] not in J.PRE_PLAN:
        return err(BUSY_MSG, 409)
    spawn(J.message(job_id, text, meta))
    return {"ok": True}


@app.post("/api/projects/{job_id}/approve")
async def approve(job_id: str):
    """Blocked (409) while a required input is open: production never starts without it."""
    if not exists(job_id):
        return err("no such project", 404)
    if J.busy(job_id):
        return err(BUSY_MSG, 409)
    open_ = open_inputs(job_id)
    if open_:
        return err("Required inputs still need to be provided or skipped: " + ", ".join(r.get("label") or r["id"] for r in open_), 409, open=open_)
    spawn(J.approve(job_id))
    return {"ok": True}


@app.post("/api/projects/{job_id}/lyrics")
async def lyrics(job_id: str, request: Request):
    if not exists(job_id):
        return err("no such project", 404)
    text = ((await body_of(request)).get("text") or "").strip()
    if not text:
        return err("Paste the lyrics text.")
    return await save_lyrics(job_id, text)


@app.post("/api/projects/{job_id}/waive")
async def waive_input(job_id: str, request: Request):
    if not exists(job_id):
        return err("no such project", 404)
    waive(job_id, str((await body_of(request)).get("input") or ""))
    return J.snapshot(job_id)


@app.post("/api/projects/{job_id}/unwaive")
async def unwaive_input(job_id: str, request: Request):
    if not exists(job_id):
        return err("no such project", 404)
    unwaive(job_id, str((await body_of(request)).get("input") or ""))
    return J.snapshot(job_id)


app.post("/api/projects/{job_id}/resume")(act(J.resume))
app.post("/api/projects/{job_id}/accept")(act(J.accept))
app.post("/api/projects/{job_id}/retry")(act(J.retry))
app.post("/api/projects/{job_id}/critique")(act(J.critique))


@app.post("/api/projects/{job_id}/settings")
async def settings(job_id: str, request: Request):
    """Review/fix round limits. Allowed any time (also while agents work): the next check uses the new value."""
    if not exists(job_id):
        return err("no such project", 404)
    try:
        return J.set_rounds(job_id, await body_of(request))
    except ValueError as e:
        return err(str(e))


@app.post("/api/projects/{job_id}/quality")
async def quality(job_id: str, request: Request):
    """fast / standard / fine. Upgrading a finished film starts a new final review under the stricter bar."""
    if not exists(job_id):
        return err("no such project", 404)
    try:
        if J.set_quality(job_id, (await body_of(request)).get("quality"))["upgrade"]:
            spawn(J.critique(job_id))
        return J.snapshot(job_id)
    except ValueError as e:
        return err(str(e))


@app.post("/api/projects/{job_id}/style-preset")
async def set_style_preset(job_id: str, request: Request):
    """Apply (or clear with null) an instant style preset. Before the plan exists it just sets it; in plan review it replans."""
    if not exists(job_id):
        return err("no such project", 404)
    if J.busy(job_id) and load(job_id)["stage"] not in J.PRE_PLAN:
        return err(BUSY_MSG, 409)
    preset = (await body_of(request)).get("preset") or None
    try:
        await asyncio.wait_for(asyncio.shield(_start_preset(job_id, preset)), 5)
    except asyncio.TimeoutError:
        pass   # a replan was started and keeps running; progress arrives over /events
    except J.PresetNotAllowed as e:
        return err(str(e), 409)
    except ValueError as e:
        return err(str(e))
    return J.snapshot(job_id)


def _start_preset(job_id: str, preset: str | None) -> "asyncio.Future":
    f = asyncio.ensure_future(J.apply_preset(job_id, preset))
    _tasks.add(f)
    f.add_done_callback(_tasks.discard)
    return f


@app.post("/api/projects/{job_id}/cancel")
async def cancel(job_id: str):
    if not exists(job_id):
        return err("no such project", 404)
    J.cancel(job_id)
    return {"ok": True}


@app.get("/api/projects/{job_id}/events")
async def events(job_id: str, request: Request):
    """Live events for one project (Server-Sent Events); a comment ping every 20 s keeps proxies from closing it."""
    if not exists(job_id):
        return err("no such project", 404)
    q = bus.subscribe(job_id)

    async def stream():
        try:
            yield ": connected\n\n"   # headers go out now: the browser's 'open' (the UI reloads on it) waits for them
            while True:
                if await request.is_disconnected():
                    break
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=20)
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
                    continue
                yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
        finally:
            bus.unsubscribe(job_id, q)
    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"})


@app.get("/files/{job_id}/{path:path}")
async def files(job_id: str, path: str):
    """Project files (images, video, markdown), confined to the project folder."""
    if not exists(job_id):
        return err("no such project", 404)
    base = dir_of(job_id).resolve()
    p = (base / path).resolve()
    if base not in p.parents or not p.is_file():
        return JSONResponse({"error": "not found"}, status_code=404)
    return FileResponse(p, headers={"Cache-Control": "no-cache"})


# the prebuilt UI (web/dist); / and any other non-API path fall back to index.html (client-side routing)
_dist = web_dir()
if _dist:
    if (_dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=_dist / "assets"), name="assets")

    @app.get("/{path:path}")
    async def spa(path: str):
        if path.startswith(("api/", "files/")):
            return JSONResponse({"error": "not found"}, status_code=404)
        f = (_dist / path).resolve()
        if path and _dist.resolve() in f.parents and f.is_file():
            return FileResponse(f)
        return FileResponse(_dist / "index.html")
else:
    @app.get("/")
    async def no_ui():
        return JSONResponse({"ok": True, "note": "The web UI (web/dist) is not built. The API is available under /api."})


def main() -> None:
    import uvicorn

    import socket
    with socket.socket() as sock:
        if sock.connect_ex((HOST, PORT)) == 0:
            print(f"Port {PORT} is already in use. ReelReanimate may already be open at http://localhost:{PORT}. Set PORT to use another port.")
            sys.exit(1)
    print(f"ReelReanimate -> http://localhost:{PORT}")
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
