"""Background render of passed segments.

Engines with a frame cache (render.py --frames) declare production.json "prerender": { cwd, args|cmd with {start} {end} }.
When a segment passes review its final frames are rendered in the background, one segment at a time per project (they share
out/frames/manifest.json), so assembly only redraws what changed afterwards. The processes are tool processes: cancel stops them.
"""
from __future__ import annotations

import asyncio
import os
import re
import time

from .runtime_bootstrap import tool_env
from .runner import kill_tree, spawn_tool
from .store import dir_of, load, log, python_cmd, read_json

_queue: dict[str, asyncio.Future] = {}
_procs: dict[str, set] = {}
_stopped: set[str] = set()   # projects whose background renders were stopped: queued ones must not start later
ASSEMBLY_WAIT_S = float(os.environ.get("PRERENDER_WAIT_MS", 10 * 60e3)) / 1000


def max_seconds(seconds: float) -> float:
    return max(600.0, seconds * 24 * 6)   # ~6 s a frame at worst, never under 10 min


def reset_prerenders(job_id: str) -> None:
    _stopped.discard(job_id)


def stop_prerenders(job_id: str) -> None:
    _stopped.add(job_id)
    for p in list(_procs.get(job_id, ())):
        kill_tree(p)
    _queue.pop(job_id, None)


async def wait_prerenders(job_id: str, max_s: float | None = None) -> None:
    q = _queue.get(job_id)
    if not q:
        return
    max_s = ASSEMBLY_WAIT_S if max_s is None else max_s
    try:
        await asyncio.wait_for(asyncio.shield(q), max_s)
    except asyncio.TimeoutError:
        log(job_id, {"type": "error", "text": f"Background render exceeded {round(max_s / 60)} minutes; stopping it, assembly will render what is missing"})
        stop_prerenders(job_id)
    except Exception:  # noqa: BLE001 - a failed prerender is not fatal
        pass


def resolve_command(args: list[str]) -> tuple[str, list[str]]:
    """'python'/'python3'/'py' mean this app's own interpreter (the frozen exe has no separate python on the machine)."""
    if args and args[0].lower() in ("python", "python3", "py", "python.exe"):
        py = python_cmd()
        return py[0], [*py[1:], *args[1:]]
    return args[0], args[1:]


def prerender(job_id: str, chunk: dict) -> None:
    d = dir_of(job_id)
    pr = (read_json(d / "build" / "production.json") or {}).get("prerender") or {}
    if not pr.get("cmd") and not pr.get("args"):
        return
    shots = [s for s in (read_json(d / "plan.json") or {}).get("shots") or []
             if s.get("id") in chunk["shots"] and s.get("start_s") is not None and s.get("end_s") is not None]
    if not shots:
        return
    a, b = min(s["start_s"] for s in shots), max(s["end_s"] for s in shots)

    def fill(x: str) -> str:
        return x.replace("{start}", f"{a:.3f}").replace("{end}", f"{b:.3f}")
    # "args": ["python", "render.py", ...] keeps arguments with spaces intact; "cmd" is split on whitespace
    argv = [fill(x) for x in pr["args"]] if pr.get("args") else re.split(r"\s+", fill(pr["cmd"]).strip())
    cwd = str(d / (pr.get("cwd") or "build"))

    async def run() -> None:
        if job_id in _stopped or load(job_id).get("stage") == "error":
            return
        log(job_id, {"type": "tool", "name": "prerender", "detail": f"{chunk['id']} {a:.2f}-{b:.2f} s: {' '.join(argv)}"})
        t0 = time.time()
        bin_, rest = resolve_command(argv)
        try:
            p = await spawn_tool(job_id, bin_, rest, cwd=cwd, env=tool_env()[0], capture=False)
        except OSError:
            log(job_id, {"type": "error", "text": f"Background render {chunk['id']}: failed to start (assembly will re-render)"})
            return
        procs = _procs.setdefault(job_id, set())
        procs.add(p)
        try:
            await asyncio.wait_for(p.wait(), max_seconds(b - a))   # a render that never exits must not hold the queue
            ok = p.returncode == 0
        except asyncio.TimeoutError:
            kill_tree(p)
            ok = False
        procs.discard(p)
        log(job_id, {"type": "text" if ok else "error", "text": f"Background render {chunk['id']}: " + (f"done ({round(time.time() - t0)} s)" if ok else "failed (assembly will re-render)")})

    prev = _queue.get(job_id)

    async def chained() -> None:
        if prev:
            try:
                await prev
            except Exception:  # noqa: BLE001
                pass
        await run()
    _queue[job_id] = asyncio.ensure_future(chained())
