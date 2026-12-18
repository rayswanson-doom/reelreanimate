"""One flow per project. Every entry point that does work (start, approve, retry, resume, accept, a note that triggers a
replan or revise) runs inside ``run()``: a second one is refused while the first is going, and ``cancel()`` reaches
everything the flow started: the agent turns (through the run's cancel flag) and every tool process (whole process tree).
"""
from __future__ import annotations

import asyncio
import os
import signal
import subprocess
import sys
from typing import Any, Awaitable, Callable, TypeVar

T = TypeVar("T")
IS_WIN = sys.platform == "win32"


class Busy(Exception):
    code = 409

    def __init__(self) -> None:
        super().__init__("The agent is working. Please wait for this turn to finish.")


class Cancel:
    """Cancellation token: a flag plus an event so waiters (agent slots) wake up."""

    def __init__(self) -> None:
        self.event = asyncio.Event()

    def set(self) -> None:
        self.event.set()

    @property
    def is_set(self) -> bool:
        return self.event.is_set()


_runs: dict[str, Cancel] = {}
_kids: dict[str, set[asyncio.subprocess.Process]] = {}
_NEVER = Cancel()  # turns and tools started outside a flow have nothing to cancel them


def active(job_id: str) -> bool:
    return job_id in _runs


async def run(job_id: str, fn: Callable[[], Awaitable[T]]) -> T:
    if job_id in _runs:
        raise Busy()
    _runs[job_id] = Cancel()
    try:
        return await fn()
    finally:
        _runs.pop(job_id, None)


def signal_of(job_id: str) -> Cancel:
    return _runs.get(job_id, _NEVER)


def aborted(job_id: str) -> bool:
    c = _runs.get(job_id)
    return bool(c and c.is_set)


def kill_tree(proc: asyncio.subprocess.Process) -> None:
    """The CLI or tool and everything it started (ffmpeg, Chrome, yt-dlp...). POSIX: the child leads its own group."""
    if proc.pid is None or proc.returncode is not None:
        return
    try:
        if IS_WIN:
            subprocess.run(["taskkill", "/pid", str(proc.pid), "/T", "/F"], capture_output=True, check=False)
        else:
            os.killpg(proc.pid, signal.SIGTERM)
    except (OSError, ProcessLookupError):
        try:
            proc.terminate()
        except ProcessLookupError:
            pass


def popen_kwargs() -> dict[str, Any]:
    """Own process group on POSIX so a cancel stops the renders and browsers a tool started too."""
    kw: dict[str, Any] = {}
    if IS_WIN:
        kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    else:
        kw["start_new_session"] = True
    return kw


async def spawn_tool(job_id: str, cmd: str, args: list[str], *, cwd: str | None = None, env: dict[str, str] | None = None,
                     capture: bool = True) -> asyncio.subprocess.Process:
    """A tool process for this project (analyze.py, align_lyrics.py, background renders): stopped by cancel()/stop_all()."""
    pipe = asyncio.subprocess.PIPE if capture else asyncio.subprocess.DEVNULL
    proc = await asyncio.create_subprocess_exec(cmd, *args, cwd=cwd, env=env, stdin=asyncio.subprocess.DEVNULL,
                                                stdout=pipe, stderr=pipe, **popen_kwargs())
    _kids.setdefault(job_id, set()).add(proc)
    if signal_of(job_id).is_set:
        kill_tree(proc)
    asyncio.ensure_future(_forget(job_id, proc))
    return proc


async def _forget(job_id: str, proc: asyncio.subprocess.Process) -> None:
    await proc.wait()
    _kids.get(job_id, set()).discard(proc)


def cancel(job_id: str) -> None:
    c = _runs.get(job_id)
    if c:
        c.set()
    for p in list(_kids.get(job_id, ())):
        kill_tree(p)


def stop_all() -> None:
    for jid in set(_runs) | set(_kids):
        cancel(jid)
