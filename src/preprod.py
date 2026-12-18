"""Pre-production: measure the reference (analyze.py), style it (director), then the plan as a small DAG.

The director writes the plan core, every character (one agent each) and the assets (one agent) are drafted at the same time,
then the director merges them and paints the style frames with the real cast. Ends in plan_review, waiting for the user.
"""
from __future__ import annotations

import asyncio
import os
import re

from .paths import ROOT
from .runner import aborted, spawn_tool
from .store import SCRIPTS, chat, dir_of, disk_warning, load, log, python_cmd, read_json, set_stage, update
from .turn import step, turn


async def analyze(job_id: str) -> bool:
    j, d = load(job_id), dir_of(job_id)
    ref = j["reference"]
    src = ref["src"] if ref["type"] == "url" else str(d / ref["src"])
    set_stage(job_id, "analyzing")
    log(job_id, {"type": "tool", "name": "analyze.py", "detail": ref["src"]})
    py = python_cmd()
    try:
        p = await spawn_tool(job_id, py[0], [*py[1:], str(SCRIPTS / "analyze.py"), src, "--out", str(d / "analysis")], cwd=str(ROOT),
                             env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    except OSError as e:
        set_stage(job_id, "error", failed="analyzing", error=f"{py[0]} could not be started ({e}). Run the prerequisites check (/api/doctor).")
        return False

    async def out() -> None:
        assert p.stdout
        async for raw in p.stdout:
            for line in raw.decode("utf8", errors="replace").splitlines():
                if line.strip():
                    log(job_id, {"type": "text", "text": line})

    async def err() -> None:
        assert p.stderr
        async for raw in p.stderr:
            s = raw.decode("utf8", errors="replace")
            if not re.search(r"Warning|warn\(", s, re.I):
                log(job_id, {"type": "error", "text": s[:400]})
    await asyncio.gather(out(), err())
    code = await p.wait()
    ok = code == 0 and (d / "analysis" / "report.json").exists()
    if not ok:
        set_stage(job_id, "error", failed="analyzing", error="Cancelled" if aborted(job_id) else "analyze.py failed")
    return ok


async def from_analysis(job_id: str) -> None:
    disk_warning(job_id)
    if not await analyze(job_id):
        return
    await from_style(job_id)


STYLE_OUT = ["analysis/STYLE.md", "analysis/route.json", "analysis/peaks.json"]   # peaks: the reference's goosebump moments


async def from_style(job_id: str) -> None:
    if not await step(job_id, "styling", "style", {}, STYLE_OUT, "styled"):
        return
    await pre_production(job_id)


async def pre_production(job_id: str) -> bool:
    d = dir_of(job_id)
    if not await step(job_id, "planning", "plan", {}, ["plan.json", "STORYBOARD.md"]):
        return False
    plan = read_json(d / "plan.json") or {}
    chars = [c for c in plan.get("characters") or [] if c and c.get("id") and c.get("file") and re.match(r"^build/", c["file"])]
    need_assets = any(a and a.get("status") == "to_fetch" for a in plan.get("assets") or [])

    async def cast(c: dict) -> dict:
        r = await turn(job_id, "pre_cast", {"character": c}, [c["file"]], session=f"cast-{c['id']}", who=f"cast-{c['id']}")
        return {"what": f"character {c.get('name') or c['id']}", "ok": r.ok}

    async def assets() -> dict:
        r = await turn(job_id, "pre_assets", {}, ["assets/fetched.json"], session="fresh", who="assets")
        return {"what": "assets", "ok": r.ok}
    work = [cast(c) for c in chars] + ([assets()] if need_assets else [])
    if work:
        parts = [f"{len(chars)} character{'s' if len(chars) > 1 else ''}" if chars else "", "the assets" if need_assets else ""]
        chat(job_id, "system", f"Plan core done. Now drafting {' and '.join(x for x in parts if x)} in parallel")
    results = await asyncio.gather(*work)   # a failed helper is not fatal: the director finishes that part next
    if not await step(job_id, "planning", "plan_frames", {"results": list(results)}, ["plan.json"], "plan_review"):
        return False
    return await flush_notes(job_id)


async def flush_notes(job_id: str) -> bool:
    """Notes the user sent while the plan was being written: folded in with a replan as soon as the plan exists."""
    notes = load(job_id).get("pendingNotes") or []
    if not notes:
        return True
    update(job_id, lambda x: x.update(pendingNotes=[]))
    chat(job_id, "system", "Adding the notes you sent while the plan was being written")
    if not await step(job_id, "replanning", "replan", {"message": "\n\n".join(notes)}, ["plan.json"], "plan_review"):
        return False
    return await flush_notes(job_id)
