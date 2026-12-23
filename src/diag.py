"""Run a project tool (analyze.py ...) and keep everything needed to explain a failure.

A failed tool used to leave only "analyze.py failed". Now the full record (command, cwd, env overrides, exit code, stdout and
stderr tails, and the script's own structured ANALYZE_ERROR line when present) goes to events.jsonl and to job.errorDetail,
which the UI shows under "Technical details".
"""
from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field
from typing import Any

from .runner import aborted, spawn_tool
from .store import log, update

TAIL = 8000          # chars kept per stream in the stored record
LINE = 4000          # chars kept per live log line


@dataclass
class ToolRun:
    returncode: int | None
    cmd: list[str]
    cwd: str | None
    env: dict[str, str]
    stdout: str = ""
    stderr: str = ""
    structured: dict[str, Any] | None = None
    spawn_error: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.returncode == 0

    def record(self) -> dict[str, Any]:
        return {"cmd": self.cmd, "cwd": self.cwd, "env": self.env, "returncode": self.returncode, "spawnError": self.spawn_error,
                "structured": self.structured, "stdoutTail": self.stdout[-TAIL:], "stderrTail": self.stderr[-TAIL:]}

    def summary(self, name: str) -> str:
        """One plain sentence for job.error: the script's own message if it gave one, else the last meaningful stderr line."""
        if self.spawn_error:
            return f"{name} could not be started: {self.spawn_error}"
        if self.structured:
            m = f"{name}: {self.structured.get('message')}"
            return m + (f" ({self.structured['hint']})" if self.structured.get("hint") else "")
        lines = [l for l in self.stderr.splitlines() if l.strip() and not re.search(r"^\s+(File|\^)|Warning", l)]
        return f"{name} failed (exit {self.returncode})" + (f": {lines[-1][:300]}" if lines else "")


def parse_structured(stderr: str) -> dict[str, Any] | None:
    for line in reversed(stderr.splitlines()):
        if line.startswith("ANALYZE_ERROR "):
            try:
                return json.loads(line[len("ANALYZE_ERROR "):])
            except ValueError:
                return None
    return None


async def run_logged(job_id: str, name: str, cmd: str, args: list[str], *, cwd: str | None, env: dict[str, str], overrides: dict[str, str]) -> ToolRun:
    """spawn_tool + live log lines + a final `tool_result` event with the whole record."""
    full = [cmd, *args]
    try:
        p = await spawn_tool(job_id, cmd, args, cwd=cwd, env=env)
    except OSError as e:
        tr = ToolRun(None, full, cwd, overrides, spawn_error=str(e))
        log(job_id, {"type": "tool_result", "name": name, "ok": False, **tr.record()})
        return tr
    out: list[str] = []
    err: list[str] = []

    async def pump(stream: asyncio.StreamReader | None, sink: list[str], kind: str) -> None:
        assert stream
        async for raw in stream:
            text = raw.decode("utf8", errors="replace").rstrip("\r\n")
            sink.append(text)
            if text.strip() and not (kind == "error" and re.search(r"Warning|warn\(", text, re.I)):
                log(job_id, {"type": "text" if kind == "text" else "error", "text": text[:LINE]})
    await asyncio.gather(pump(p.stdout, out, "text"), pump(p.stderr, err, "error"))
    code = await p.wait()
    stderr = "\n".join(err)
    tr = ToolRun(code, full, cwd, overrides, "\n".join(out), stderr, parse_structured(stderr))
    log(job_id, {"type": "tool_result", "name": name, "ok": code == 0, "cancelled": aborted(job_id), **tr.record()})
    return tr


def store_detail(job_id: str, name: str, tr: ToolRun) -> None:
    """Attach the record to the job so the UI can show it next to the error."""
    rec = {"tool": name, **tr.record()}
    update(job_id, lambda j: j.update(errorDetail=rec))
