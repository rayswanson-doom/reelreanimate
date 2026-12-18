"""Agent adapters: run one turn of Claude Code or Codex headlessly, stream normalised events, return the session id so the
next turn continues the same conversation.

``run_agent(kind, cwd, prompt, session_id, on_event, cancel, env)`` -> ``AgentResult``. Normalised events:
``session`` (id), ``text``, ``thinking``, ``tool`` (name, detail), ``error`` (text), ``done`` (ok, text, cost).
The prompt always goes through stdin, so nothing user-typed ever lands on a command line.
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
import time
from dataclasses import dataclass
from typing import Any, Callable

from .runner import IS_WIN, Cancel, kill_tree, popen_kwargs

CLAUDE_TOOLS = "Bash,Read,Write,Edit,Glob,Grep,Skill,WebFetch,WebSearch,TodoWrite"
Emit = Callable[[dict], None]


@dataclass
class AgentResult:
    session_id: str | None
    text: str
    ok: bool
    code: int | None
    stderr: str
    last_error: str


@dataclass
class TurnState:
    session_id: str | None = None
    text: str = ""
    ok: bool = False
    cost: float | None = None
    last_error: str = ""


@dataclass
class DropTrack:
    n: int = 0
    sample: str = ""


def short(v: Any, n: int = 400) -> str:
    s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    return s if len(s) <= n else s[:n] + "..."


def agent_bin(kind: str) -> str:
    """Executable for an agent. CLAUDE_BIN / CODEX_BIN override (also how tests inject a fake agent)."""
    if kind == "claude":
        return os.environ.get("CLAUDE_BIN") or shutil.which("claude") or "claude"
    env = os.environ.get("CODEX_BIN")
    if env:
        return env
    if IS_WIN and os.environ.get("APPDATA"):
        npm = os.path.join(os.environ["APPDATA"], "npm", "codex.cmd")
        if os.path.exists(npm):
            return npm
    return shutil.which("codex") or "codex"


def claude_args(session_id: str | None) -> list[str]:
    a = ["-p", "--output-format", "stream-json", "--verbose", "--permission-mode", "acceptEdits", "--allowedTools", CLAUDE_TOOLS]
    if session_id:
        a += ["--resume", session_id]
    return a


def parse_claude(obj: dict, emit: Emit, st: TurnState) -> None:
    sid = obj.get("session_id")
    if sid and sid != st.session_id:
        st.session_id = sid
        emit({"type": "session", "id": sid})
    msg = obj.get("message") or {}
    if obj.get("type") == "assistant" and msg.get("content"):
        for c in msg["content"]:
            t = c.get("type")
            if t == "text" and (c.get("text") or "").strip():
                st.text = c["text"]
                emit({"type": "text", "text": c["text"]})
            elif t == "thinking" and (c.get("thinking") or "").strip():
                emit({"type": "thinking", "text": short(c["thinking"], 1200)})
            elif t == "tool_use":
                i = c.get("input") or {}
                emit({"type": "tool", "name": c.get("name"),
                      "detail": short(i.get("command") or i.get("file_path") or i.get("skill") or i.get("pattern") or i)})
    if obj.get("type") == "result":
        st.ok = obj.get("subtype") == "success" and not obj.get("is_error")
        if obj.get("result"):
            st.text = obj["result"]
        st.cost = obj.get("total_cost_usd")


def codex_args(session_id: str | None, cwd: str) -> list[str]:
    # No approval prompts (headless). Codex's workspace-write sandbox cannot start Chrome and every render needs it, so the
    # default is full access, the same reach Claude Code gets with Bash allowed. CODEX_SANDBOX=workspace-write keeps it.
    mode = os.environ.get("CODEX_SANDBOX") or "danger-full-access"
    common = ["--json", "--skip-git-repo-check", "-c", f"sandbox_mode={mode}", "-c", "approval_policy=never"]
    if mode == "workspace-write":
        common += ["-c", "sandbox_workspace_write.network_access=true"]
    return ["exec", "resume", *common, session_id, "-"] if session_id else ["exec", *common, "-C", cwd, "-"]


def parse_codex(obj: dict, emit: Emit, st: TurnState) -> None:
    sid = obj.get("thread_id") or obj.get("session_id") or obj.get("conversation_id")
    if sid and sid != st.session_id:
        st.session_id = sid
        emit({"type": "session", "id": sid})
    it, t = obj.get("item"), obj.get("type")
    if it:
        k = it.get("type")
        if t == "item.completed" and k == "agent_message" and it.get("text"):
            st.text = it["text"]
            emit({"type": "text", "text": it["text"]})
        elif t == "item.started" and k == "command_execution":
            emit({"type": "tool", "name": "shell", "detail": short(it.get("command"))})
        elif t == "item.completed" and k == "reasoning" and (it.get("text") or "").strip():
            emit({"type": "thinking", "text": short(it["text"], 1200)})
        elif t == "item.completed" and k == "file_change":
            emit({"type": "tool", "name": "edit", "detail": short(", ".join(c.get("path", "") for c in it.get("changes") or []))})
    if t == "turn.completed":
        st.ok = True
    if t in ("turn.failed", "error"):
        st.ok = False
        emit({"type": "error", "text": short((obj.get("error") or {}).get("message") or obj.get("message") or obj, 400)})


def feed_stdout(line: str, is_claude: bool, emit: Emit, st: TurnState, drop: DropTrack) -> None:
    """One stdout line: valid JSON goes to the parsers, anything else is counted (CLI warnings, truncated lines)."""
    try:
        obj = json.loads(line)
        if not isinstance(obj, dict):
            raise ValueError
    except ValueError:
        drop.n += 1
        drop.sample = drop.sample or line[:200]
        return
    (parse_claude if is_claude else parse_codex)(obj, emit, st)


def note_dropped(st: TurnState, drop: DropTrack, emit: Emit) -> None:
    """If the CLI produced no text and nothing explains why, say what was dropped so the error card names a cause."""
    if st.text or drop.n == 0 or st.last_error:
        return
    emit({"type": "error", "text": f"dropped {drop.n} non-JSON stdout line(s), first 200 chars: {drop.sample}"})


async def run_agent(*, kind: str, cwd: str, prompt: str, session_id: str | None = None, on_event: Callable[[dict], None] = lambda e: None,
                    cancel: Cancel | None = None, env: dict[str, str] | None = None) -> AgentResult:
    st = TurnState(session_id=session_id)

    def emit(e: dict) -> None:
        if e["type"] == "error":
            st.last_error = e["text"]  # kept for the job's error card
        on_event(e)

    drop = DropTrack()
    is_claude = kind == "claude"
    cmd = agent_bin(kind)
    args = claude_args(session_id) if is_claude else codex_args(session_id, cwd)
    full_env = {**os.environ, **(env or {}), "HYPERFRAMES_NO_TELEMETRY": "1", "DO_NOT_TRACK": "1", "PYTHONIOENCODING": "utf-8"}
    try:
        proc = await asyncio.create_subprocess_exec(cmd, *args, cwd=cwd, env=full_env, stdin=asyncio.subprocess.PIPE,
                                                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                                                    limit=16 * 1024 * 1024, **popen_kwargs())
    except OSError as e:
        emit({"type": "error", "text": f"{cmd} failed to start: {e}"})
        on_event({"type": "done", "ok": False, "text": "", "cost": None})
        return AgentResult(session_id, "", False, None, "", st.last_error)

    waiter = None
    if cancel is not None:
        if cancel.is_set:
            kill_tree(proc)
        else:
            async def watch() -> None:
                await cancel.event.wait()
                kill_tree(proc)
            waiter = asyncio.ensure_future(watch())

    err_lines: list[str] = []

    async def read_out() -> None:
        assert proc.stdout
        async for raw in proc.stdout:
            line = raw.decode("utf8", errors="replace").strip()
            if line:
                feed_stdout(line, is_claude, emit, st, drop)

    async def read_err() -> None:
        assert proc.stderr
        async for raw in proc.stderr:
            line = raw.decode("utf8", errors="replace").rstrip()
            err_lines.append(line)
            if line.strip() and "DeprecationWarning" not in line and "ExperimentalWarning" not in line:
                emit({"type": "error", "text": short(line, 400)})

    async def feed_in() -> None:
        assert proc.stdin
        try:
            proc.stdin.write(prompt.encode("utf8"))
            await proc.stdin.drain()
            proc.stdin.close()
        except (BrokenPipeError, ConnectionResetError):
            pass

    await asyncio.gather(feed_in(), read_out(), read_err())
    code = await proc.wait()
    if waiter:
        waiter.cancel()
    err = "\n".join(err_lines)
    if code != 0:
        st.ok = False
    elif not is_claude and st.ok is False and not err.strip():
        st.ok = True
    note_dropped(st, drop, emit)
    on_event({"type": "done", "ok": st.ok, "text": st.text, "cost": st.cost})
    return AgentResult(st.session_id, st.text, st.ok, code, err[-2000:], st.last_error)


# ---------------------------------------------------------------------------------------------------------------------
async def probe(cmd: str) -> str | None:
    """First line of `<cmd> --version`, or None. Async: a slow cold Windows shell must not stall the server."""
    try:
        proc = await asyncio.create_subprocess_exec(cmd, "--version", stdin=asyncio.subprocess.DEVNULL,
                                                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, **popen_kwargs())
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=20)
    except (OSError, asyncio.TimeoutError):
        return None
    if proc.returncode != 0:
        return None
    lines = out.decode("utf8", errors="replace").strip().splitlines()
    return lines[0] if lines else None


async def agent_status() -> dict[str, str | None]:
    claude, codex = await asyncio.gather(probe(agent_bin("claude")), probe(agent_bin("codex")))
    return {"claude": claude, "codex": codex}


DEFAULT_TTL_MS = 5 * 60 * 1000
MISS_TTL_MS = 30 * 1000


def ttl_from_env(v: str | None) -> int:
    """Unset, empty or not a non-negative number -> the default, never a silently disabled cache."""
    try:
        n = float(v) if v is not None and v.strip() != "" else float("nan")
    except ValueError:
        return DEFAULT_TTL_MS
    return int(n) if n == n and n >= 0 and n != float("inf") else DEFAULT_TTL_MS


def create_agent_cache(detect: Callable[[], Any] = agent_status, ttl_ms: int | None = None, now: Callable[[], float] = time.monotonic):
    """A stale answer is served at once while a background probe refreshes it; an answer with a missing agent goes stale
    sooner so a fresh install shows up quickly; ``status(True)`` waits for a new probe."""
    ttl = ttl_from_env(os.environ.get("AGENTS_TTL_MS")) if ttl_ms is None else ttl_ms
    state: dict[str, Any] = {"cached": None, "at": 0.0, "running": None}

    async def do_probe() -> dict:
        try:
            s = await detect()
            state["cached"], state["at"] = s, now()
            return s
        finally:
            state["running"] = None

    def probe_task() -> asyncio.Future:
        if state["running"] is None:
            state["running"] = asyncio.ensure_future(do_probe())
        return state["running"]

    async def status(force: bool = False) -> dict:
        if state["cached"] is None or force or ttl == 0:
            return await probe_task()
        c = state["cached"]
        eff = ttl if c.get("claude") and c.get("codex") else min(ttl, MISS_TTL_MS)
        if (now() - state["at"]) * 1000 >= eff:
            t = probe_task()
            t.add_done_callback(lambda f: f.exception())  # background refresh: never raise into the request
        return c

    return status
