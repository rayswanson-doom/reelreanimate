"""The final panel: a fresh critic looks only at what spans segments (seams, continuity, pacing, captions, the climaxes against
the reference) and verifies every earlier fix <-> the builders and the director revise.

finalRounds automatic revises, a few more while the list keeps shrinking (by quality mode); anything left after that is the
user's call (or, in fast mode, listed with the delivered film).
"""
from __future__ import annotations

import math
import re
from typing import Any

from .review import review_fix
from .store import chat, collect_needs, dir_of, load, now, pipe, preset, read_json, rounds, set_stage, update
from .turn import fail, step, turn


def _shots_of(m: dict) -> list[str]:
    return list(dict.fromkeys(re.findall(r"S\d+", str(m.get("shot") or ""))))


def split_by_segment(job_id: str, must: list[dict]) -> tuple[dict[str, tuple[dict, list[dict]]], list[dict]]:
    """A must-fix item is a segment's when every shot it names is in that one segment."""
    chunks = (read_json(dir_of(job_id) / "build" / "production.json") or {}).get("chunks") or []
    local: dict[str, tuple[dict, list[dict]]] = {}
    glob: list[dict] = []
    for m in must:
        shots = _shots_of(m)
        owners = {next((c["id"] for c in chunks if s in c["shots"]), None) for s in shots}
        owner = next(iter(owners)) if owners else None
        if shots and len(owners) == 1 and owner:
            ch = next(c for c in chunks if c["id"] == owner)
            local.setdefault(owner, (ch, []))[1].append(m)
        else:
            glob.append(m)
    return local, glob


def shot_issues(items: list[dict]) -> list[dict]:
    """The items as a builder's per-shot issue list. Shot ids are matched whole: a substring test handed S10's item to S1 too."""
    named = [(m, set(_shots_of(m))) for m in items]
    ids = list(dict.fromkeys(s for _, ss in named for s in sorted(ss, key=lambda x: int(x[1:]))))
    return [{"id": sid, "issues": [{"issue": (f"[{m['time']}s] " if m.get("time") is not None else "") + str(m.get("issue")), "fix": m.get("fix")} for m, ss in named if sid in ss]} for sid in ids]


async def fix_segments(job_id: str, local: dict[str, tuple[dict, list[dict]]], rnd: int) -> list[str] | None:
    """Segment items go back to the builders who made them, all at once (their conversations still hold how each shot was made).
    Returns the fixes files for the director's render and evidence, or None when a builder turn failed."""
    import asyncio
    if not local:
        return []
    chat(job_id, "system", f"Segment items go back to their builders ({', '.join(local)}) in parallel; film-wide ones to the director")

    async def go(cid: str, c: dict, items: list[dict]):
        r = await turn(job_id, "fix_chunk", {"chunk": c, "bad": shot_issues(items), "round": f"final-{rnd}", "final": True},
                       [f"out/check/shots/{cid}.fixes.json"], session=f"builder-{cid}", who=f"builder-{cid}")
        return cid, r
    results = await asyncio.gather(*(go(cid, c, items) for cid, (c, items) in local.items()))
    bad = next((r for _, r in results if not r.ok), None)
    if bad:
        fail(job_id, "revising", bad)
        return None
    return [f"out/check/shots/{cid}.fixes.json" for cid, _ in results]


async def final_panel(job_id: str) -> None:
    d = dir_of(job_id)
    st: dict[str, Any] = {"needs": 0, "total": 0, "prev": math.inf, "converging": False}

    async def review(rnd: int):
        pipe(job_id, lambda p: p.update(phase="final", final={"round": rnd}))
        if not await step(job_id, "critiquing", "critique", {"round": rnd}, ["out/check/critique.json"], None, session="fresh", who="critic"):
            return None
        c = read_json(d / "out" / "check" / "critique.json") or {}
        must = [m for m in c.get("must_fix") or [] if m]
        # a climax that loses to the reference never passes, even if the critic forgot to list a fix for it
        for pk in (x for x in c.get("peaks") or [] if (x or {}).get("verdict") == "ref_better"):
            if not any(pk.get("id") in str(m.get("issue")) for m in must):
                must.append({"shot": pk.get("id"), "time": (pk.get("ours") or [None])[0], "issue": f"Climax {pk.get('id')} loses to the reference: {pk.get('why') or ''}",
                             "fix": f"Add the reference hit's technique frame by frame from {pk.get('strip') or 'the climax comparison'} until it no longer loses"})
        st["total"] = (load(job_id).get("critiqueRounds") or 0) + 1   # every critic pass since approval (retries and user revisions included)
        update(job_id, lambda j: j.update(critiqueRounds=st["total"], lastCritique={"pass": not must, "must": len(must), "at": now()}))
        st["needs"] = collect_needs(job_id, c.get("needs_user"), "critic")   # never sent to the director: they wait for the user
        # Past the limit, keep going while the list is clearly shrinking (short, or at most half of the last round's) for a few
        # extra rounds (by quality mode). A list that stops shrinking stops the loop.
        shrinking = len(must) < st["prev"] and (len(must) <= 3 or len(must) <= st["prev"] / 2)
        st["converging"] = shrinking and rnd <= rounds(job_id)["finalRounds"] + preset(job_id)["converge"]
        st["prev"] = len(must)
        return must

    async def fix(must: list[dict], rnd: int) -> str:
        n = len(must)
        chat(job_id, "system", f"Final review round {st['total']}: {n} must-fix item{'s' if n > 1 else ''} (each fix needs before/after proof)")
        set_stage(job_id, "revising", error=None, failed=None)
        local, glob = split_by_segment(job_id, must)
        builder_fixes = await fix_segments(job_id, local, rnd)
        if builder_fixes is None:
            return "error"
        msg = "\n".join(f"{i + 1}. [{m.get('shot') or 'whole film'}{' ' + str(m['time']) + 's' if m.get('time') is not None else ''}] {m.get('issue')}{' -> suggestion: ' + m['fix'] if m.get('fix') else ''}" for i, m in enumerate(glob))
        ok = await step(job_id, "revising", "revise", {"message": msg, "round": rnd, "builderFixes": builder_fixes}, ["out/video.mp4", "out/check/fixes.json"])
        return "ok" if ok else "error"

    res = await review_fix(review=review, verdict=lambda must, _r: "fix" if must else "passed", fix=fix,
                           limit=lambda _m, _r: math.inf if st["converging"] else rounds(job_id)["finalRounds"] + 1)   # n automatic revises -> up to n+1 reviews
    if res.end == "error":
        return   # step() / fix_segments() already stopped the job with the reason
    if res.end == "passed":
        chat(job_id, "system", "Final review: everything the director can fix is done. What is left needs your input" if st["needs"] else f"Final review passed (round {st['total']})")
        set_stage(job_id, "needs_input" if st["needs"] else "done")
        return
    n = len(res.last or [])
    chat(job_id, "system", f"The final review still has {n} must-fix item{'s' if n > 1 else ''} and the automatic fix limit is reached. Please decide" if preset(job_id)["pauseAtLimit"]
         else f"Fast mode delivered: the final review lists {n} more item{'s' if n > 1 else ''} to fix (see the review). Upgrade the quality to fix them, starting from this film.")
    set_stage(job_id, "done")
