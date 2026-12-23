"""One agent turn: a slot from the global budget, the step's prompt, and a check that the files it must write were updated.

``turn()`` never touches the stage; ``step()`` is a turn that does (it moves the job on, or stops it in ``error`` with the reason).
"""
from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import style_presets
from .agents import AgentResult, run_agent
from .contract import check_file
from .paths import ROOT
from .prompts import PROMPTS, fix_format
from .runner import signal_of
from .store import CONFIG, chat, dir_of, list_files, load, log, mtime, quality_of, read_json, read_text, set_stage, update

# ---------- global agent slots (all projects share them) ----------
# Reviews and fixes jump the queue: a defect is fixed while the builder still has it in mind, and nobody waits on a
# review behind a fresh 30-minute build. New builds take whatever slots are left.
URGENT = {"cast_qa", "cast_fix", "shot_qa", "fix_chunk", "assemble", "critique", "revise", "replan", "plan", "style"}
_used = 0
_waiters: list[tuple[asyncio.Future, bool]] = []


async def _slot(phase: str, cancel_event: asyncio.Event, is_set: bool) -> bool:
    """False: the run was cancelled while waiting (no slot taken)."""
    global _used
    if is_set:
        return False
    if _used < CONFIG["maxAgentsGlobal"]:
        _used += 1
        return True
    fut: asyncio.Future = asyncio.get_running_loop().create_future()
    hi = phase in URGENT
    entry = (fut, hi)
    if hi:
        idx = next((i for i, (_, h) in enumerate(_waiters) if not h), None)
        _waiters.insert(len(_waiters) if idx is None else idx, entry)
    else:
        _waiters.append(entry)
    waiter = asyncio.ensure_future(cancel_event.wait())
    await asyncio.wait({fut, waiter}, return_when=asyncio.FIRST_COMPLETED)
    waiter.cancel()
    if fut.done() and fut.result():
        _used += 1
        return True
    if entry in _waiters:
        _waiters.remove(entry)
    if not fut.done():
        fut.cancel()
    return False


def _release() -> None:
    global _used
    _used -= 1
    while _waiters:
        fut, _ = _waiters.pop(0)
        if not fut.done():
            fut.set_result(True)
            return


def slots_in_use() -> int:
    return _used


@dataclass
class TurnResult:
    ok: bool
    why: str | None = None      # aborted | limit | missing | invalid | crashed
    text: str | None = None
    missing: list[str] = field(default_factory=list)
    detail: str | None = None


import re
LIMIT = re.compile(r"usage limit|rate limit|hit your limit|limit reached|quota|credit balance", re.I)


async def turn(job_id: str, phase: str, vars_: dict[str, Any], must: list[str], *, session: str = "director", who: str | None = None) -> TurnResult:
    """session: 'director' (the project's main conversation), 'fresh' (a reviewer with no stake) or any key (a builder that
    keeps its own conversation across its fix rounds). A failed turn says why."""
    j, d, cancel = load(job_id), dir_of(job_id), signal_of(job_id)
    p = {"dir": os.path.relpath(d, ROOT).replace("\\", "/"), "brief": read_text(d / "brief.md") or "",
         "inputs": list_files(job_id, "inputs", "."), "config": CONFIG, "lang": j.get("lang") or "en", "quality": quality_of(j),
         "preset_block": style_presets.prompt_block(j.get("stylePreset"), read_json(dir_of(job_id) / "analysis" / "report.json")), **vars_}
    before = [mtime(d / f) for f in must]
    sid = None if session == "fresh" else j.get("sessionId") if session == "director" else (j.get("sessions") or {}).get(session)
    label = who or ("reviewer" if session == "fresh" else session)

    async def once(prompt: str, resume: str | None) -> AgentResult | None:
        if not await _slot(phase, cancel.event, cancel.is_set):
            return None
        log(job_id, {"type": "turn", "state": "start", "phase": phase, "who": label})
        try:
            def on_event(e: dict) -> None:
                if e["type"] == "session" and session != "fresh":
                    def put(jj: dict) -> None:
                        if session == "director":
                            jj["sessionId"] = e["id"]
                        else:
                            jj["sessions"] = jj.get("sessions") or {}
                            jj["sessions"][session] = e["id"]
                    update(job_id, put)
                if e["type"] != "done":
                    log(job_id, {**e, "who": label})
            # the job folder and agent name reach harness hooks, which log their decisions to logs/harness.jsonl
            res = await run_agent(kind=j.get("agent") or "claude", cwd=str(ROOT), prompt=prompt, session_id=resume, cancel=cancel, on_event=on_event,
                                  env={"REELREANIMATE_JOB_DIR": str(d), "REELREANIMATE_AGENT": label})
        finally:
            _release()
        log(job_id, {"type": "turn", "state": "end", "phase": phase, "who": label, "ok": bool(res and res.ok) and not cancel.is_set})
        return None if cancel.is_set else res

    r = await once(PROMPTS[phase](p), sid)
    if r is None:
        return TurnResult(False, "aborted")
    missing = [f for f, b in zip(must, before) if not mtime(d / f) > b]
    # first turn after "retry": the interrupted turn may already have written everything, and the agent rightly changes
    # nothing. Existing outputs count then, so the user is not stuck retrying a finished step.
    if missing and r.ok and load(job_id).get("retryPending"):
        missing = [f for f in missing if not (d / f).exists()]
    if load(job_id).get("retryPending"):
        update(job_id, lambda x: x.pop("retryPending", None))
    if r.text:
        chat(job_id, "critic" if session == "fresh" else "agent" if session == "director" else "builder", r.text, phase=phase, who=label)
    # an account limit is the real cause even when it also left outputs missing. Only for a turn that failed: a finished
    # one may mention "rate limit" (yt-dlp output, a reviewer's notes) without being stopped by one.
    if not r.ok or missing:
        limit = next((t for t in (r.last_error, r.text, r.stderr) if t and LIMIT.search(t)), None)
        if limit:
            return TurnResult(False, "limit", r.text, missing, limit[-300:])
    if not r.ok and not missing:
        return TurnResult(False, "crashed", r.text, detail=r.stderr[-300:])
    if missing:
        return TurnResult(False, "missing", r.text, missing)

    # the files are there; do they follow CONTRACT.md? One chance to fix them, in the same conversation
    def check() -> list[str]:
        return [x for f in must if f.endswith(".json") for x in check_file(f, read_text(d / f) or "")]
    bad = check()
    if bad and r.session_id:
        log(job_id, {"type": "error", "text": f"{label}: {'; '.join(bad)}"[:400], "who": label})
        r = await once(fix_format(p["dir"], bad), r.session_id)
        if r is None:
            return TurnResult(False, "aborted")
        bad = check()
    if bad:
        return TurnResult(False, "invalid", r.text, detail="; ".join(bad[:6]))
    return TurnResult(True, text=r.text)


def fail(job_id: str, stage_name: str, res: TurnResult) -> bool:
    d = res.detail or ""
    msgs = {
        "aborted": "Cancelled",
        "limit": f"Your AI account hit its usage limit. Wait until it resets (or switch to the other AI director), then click \"Retry this step\". Message: {d}",
        "missing": f"Missing output: {', '.join(res.missing)}",
        "invalid": f"The agent's files don't follow the contract (it was asked to rewrite them once): {d}",
        "crashed": f"The agent turn failed{': ' + d if d else ''}",
    }
    set_stage(job_id, "error", failed=stage_name, error=msgs.get(res.why or "crashed", msgs["crashed"]))
    return False


async def step(job_id: str, stage_name: str, phase: str, vars_: dict[str, Any], must: list[str], next_stage: str | None = None, **opts: Any) -> bool:
    set_stage(job_id, stage_name, error=None, failed=None)
    r = await turn(job_id, phase, vars_, must, **opts)
    if not r.ok:
        return fail(job_id, stage_name, r)
    if next_stage:
        set_stage(job_id, next_stage)
    return True
