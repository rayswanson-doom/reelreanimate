"""Production after approval: setup (director) -> cast gate -> shot line (N builders in parallel; every shot is reviewed by a
fresh shot_qa as soon as it is built <-> fix_chunk; passed segments render in the background) -> assemble (director).

With OVERLAP_CAST=1 the shot line starts while the cast gate is still running. Quality is checked where defects are born
(each character, each segment), not only at the end.
"""
from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any

from .cast import cast_gate
from .prerender import prerender, reset_prerenders, wait_prerenders
from .review import blocker_free, review_fix, shared_items
from .runner import aborted
from .store import CONFIG, chat, collect_needs, dir_of, load, log, pause, pipe, preset, read_json, rounds, set_stage
from .turn import TurnResult, fail, step, turn

_shared_locks: dict[str, asyncio.Lock] = {}   # per project: one director edits shared files at a time
STATE = {"error": "error", "needs": "needs_user", "passed": "passed", "limit": "failed", "handoff": "error"}
_review_q: dict[str, asyncio.Semaphore] = {}   # at most CONFIG.maxReviews shot reviews of one project at a time (each grabs frames in Chrome)


def _review_sem(job_id: str) -> asyncio.Semaphore:
    return _review_q.setdefault(job_id, asyncio.Semaphore(max(1, CONFIG["maxReviews"])))


async def production(job_id: str, fresh: bool = False) -> bool:
    d = dir_of(job_id)
    prev: dict = {} if fresh else load(job_id).get("pipeline") or {}
    # a piece with no characters (typography, motion graphics) has no cast sheet to make
    sheet = ["out/check/cast/sheet.jpg"] if (read_json(d / "plan.json") or {}).get("characters") else []
    has_setup = not fresh and all((d / f).exists() for f in ["build/production.json", *sheet])
    # 1) director: scaffold, shared assets, cast sheets, chunk plan (skipped when resuming)
    if not has_setup:
        pipe(job_id, lambda p: p.update(phase="setup"))
        if not await step(job_id, "producing", "setup", {}, ["build/production.json", *sheet]):
            return False
    else:
        set_stage(job_id, "producing", error=None, failed=None)
    # 2) cast gate, then 3) shot building. With overlapCast they run at the same time: shots only call the shared character
    #    definitions, so cast fixes flow into them; shot REVIEWS still wait until the cast has passed.
    reset_prerenders(job_id)
    cast_task = asyncio.ensure_future(cast_gate(job_id, prev))
    if not CONFIG["overlapCast"] and not await cast_task:   # characters are final before any shot is built
        return False
    prod = read_json(d / "build" / "production.json") or {}
    chunks: list[dict] = prod.get("chunks") or []
    old = prev.get("chunks") or {}
    broken: list[TurnResult] = []   # the first agent turn that failed: reported as itself, not as "didn't pass review"
    # a segment that stopped at its round limit already has a fresh review: resuming fixes those issues first
    pipe(job_id, lambda p: p.update(phase="shots", chunks={
        c["id"]: old[c["id"]] if old.get(c["id"], {}).get("state") == "passed" else
        {"shots": c["shots"], "state": "queued", "round": 0, "fixFirst": bool(old.get(c["id"], {}).get("fixFirst")) or old.get(c["id"], {}).get("state") == "failed"}
        for c in chunks}))

    async def run_chunk(c: dict) -> bool:
        key = f"builder-{c['id']}"

        def set_(s: dict) -> None:
            pipe(job_id, lambda p: p["chunks"][c["id"]].update(s))
        if (load(job_id).get("pipeline", {}).get("chunks") or {}).get(c["id"], {}).get("state") == "passed":
            return True
        SH = d / "out" / "check" / "shots"

        def shot_file(sid: str, kind: str) -> Path:
            return SH / f"{sid}.{kind}.json"
        # Every shot gets its own fresh reviewer as soon as the builder marks it done (<shot>.done.json), while the builder
        # goes on with the next shot. Reviews still wait for the cast gate, and each one is a full review of that shot.
        reviews: dict[str, asyncio.Future] = {}
        results: dict[str, dict] = {}

        def review_shot(sid: str, rnd: int) -> asyncio.Future:
            async def go() -> bool:
                if not await cast_task:
                    return False
                async with _review_sem(job_id):
                    r = await turn(job_id, "shot_qa", {"chunk": c, "shots": [sid], "round": rnd, "out": f"out/check/shots/{sid}.review.json"},
                                   [f"out/check/shots/{sid}.review.json"], session="fresh", who=f"shot-qa-{sid}")
                if not r.ok:
                    broken.append(r)
                    return False
                rv = read_json(shot_file(sid, "review")) or {}
                entry = next((x for x in rv.get("shots") or [] if x.get("id") == sid), {"id": sid, "pass": bool(rv.get("pass")), "issues": rv.get("issues") or []})
                results[sid] = {"entry": entry, "needs": rv.get("needs_user") or [], "verified": rv.get("verified_fixes") or []}
                return True
            reviews[sid] = asyncio.ensure_future(go())
            return reviews[sid]

        def merge_review() -> None:   # the segment-level file the UI, fixes and resumes read
            allx = [x for x in c["shots"] if x in results]
            SH.mkdir(parents=True, exist_ok=True)
            (SH / f"{c['id']}.review.json").write_text(json.dumps({
                "shots": [results[x]["entry"] for x in allx], "verified_fixes": [v for x in allx for v in results[x]["verified"]],
                "needs_user": [n for x in allx for n in results[x]["needs"]]}, indent=1, ensure_ascii=False), encoding="utf8")

        reuse = bool((load(job_id)["pipeline"]["chunks"][c["id"]]).get("fixFirst")) and (SH / f"{c['id']}.review.json").exists()
        if reuse:
            set_({"fixFirst": False})
        if fresh or not (SH / f"{c['id']}.done.json").exists():
            set_({"state": "building"})
            t0 = time.time()
            seen: set[str] = set()

            async def watch() -> None:
                while True:
                    await asyncio.sleep(4)
                    for sid in c["shots"]:
                        f = shot_file(sid, "done")
                        if sid not in seen and f.exists() and f.stat().st_mtime > t0:
                            seen.add(sid)
                            review_shot(sid, 1)
            watcher = asyncio.ensure_future(watch())
            try:
                b = await turn(job_id, "build_chunk", {"chunk": c}, [f"out/check/shots/{c['id']}.done.json"], session=key, who=key)
            finally:
                watcher.cancel()
            if not b.ok:
                broken.append(b)
                set_({"state": "error"})
                return False
        if not (load(job_id)["pipeline"].get("cast") or {}).get("pass"):
            set_({"state": "waiting_cast"})
        if not await cast_task:
            set_({"state": "built"})
            return False
        todo = list(c["shots"])
        state = {"reused": False, "reuse": reuse}

        async def review(rnd: int):
            set_({"state": "reviewing", "round": rnd})
            if state["reuse"]:   # after a user note the latest review is still valid: fix first
                rv = read_json(SH / f"{c['id']}.review.json") or {}
                for e in rv.get("shots") or []:
                    results[e["id"]] = {"entry": e, "needs": [], "verified": []}
                state["reuse"], state["reused"] = False, True
            else:
                for sid in todo:
                    if sid not in reviews or rnd > 1:   # round 1: shots the watcher missed
                        review_shot(sid, rnd)
                ok = await asyncio.gather(*(reviews[sid] for sid in todo))
                if False in ok:
                    return None
                merge_review()
            return {"needs": [n for x in c["shots"] for n in (results.get(x) or {}).get("needs", [])],
                    "bad": [e for e in (results[x]["entry"] for x in c["shots"] if x in results) if not blocker_free(e)]}

        def limit(r: dict, _rnd: int) -> int:
            # a reused review is not a round: the user's note still gets its fixes. One blocker left at the limit: one more
            # round instead of pausing (a real run sat 23 minutes waiting to say "fix it")
            blockers = [x for e in r["bad"] for x in e.get("issues") or [] if x.get("severity") != "polish"]
            return rounds(job_id)["chunkRounds"] + (1 if state["reused"] else 0) + (1 if len(blockers) <= 1 else 0)

        async def fix(r: dict, rnd: int) -> str:
            nonlocal todo
            bad = r["bad"]
            set_({"state": "fixing"})
            f = await turn(job_id, "fix_chunk", {"chunk": c, "bad": bad, "round": rnd, "message": load(job_id).get("userNote")},
                           [f"out/check/shots/{c['id']}.fixes.json"], session=key, who=key)
            if not f.ok:
                broken.append(f)
                return "error"
            # shared-file problems (rig, cast, common assets) cannot be fixed by a builder: the director fixes them right now,
            # one at a time across segments, before this segment is reviewed again
            shared = shared_items(read_json(SH / f"{c['id']}.fixes.json"))
            if shared:
                set_({"state": "shared_fix"})
                async with _shared_locks.setdefault(job_id, asyncio.Lock()):
                    r2 = await turn(job_id, "shared_fix", {"chunk": c, "items": shared}, [f"out/check/shots/{c['id']}.shared.json"], who="director")
                    if not r2.ok:
                        log(job_id, {"type": "error", "text": f"Shared-file fix did not finish ({c['id']})"})
                if r2.ok:   # the builder applies the new shared feature in the same round, so the next review sees it
                    set_({"state": "fixing"})
                    g = await turn(job_id, "fix_chunk", {"chunk": c, "round": rnd, "message": load(job_id).get("userNote"),
                                                         "bad": [{"id": x.get("shot") or "", "issues": [{"issue": x.get("issue"), "fix": "The director already fixed the shared file; apply it as described in shared.json's api"}]} for x in shared]},
                                   [f"out/check/shots/{c['id']}.fixes.json"], session=key, who=key)
                    if not g.ok:
                        broken.append(g)
                        return "error"
            ids = [e.get("id") for e in bad] + [x.get("shot") for x in shared]
            todo = [x for i, x in enumerate(ids) if x and x in c["shots"] and ids.index(x) == i]
            return "ok"

        res = await review_fix(review=review, limit=limit, fix=fix,
                               verdict=lambda r, _rnd: "needs" if collect_needs(job_id, r["needs"], f"shot-qa-{c['id']}") else "fix" if r["bad"] else "passed")
        if res.end == "limit" and not preset(job_id)["pauseAtLimit"]:
            # fast mode: carry on with what is left (the final review sees the whole film; the user can upgrade the mode)
            left = len([x for e in res.last["bad"] for x in e.get("issues") or [] if x.get("severity") != "polish"])
            set_({"state": "passed", "open": len(res.last["bad"]), "acceptedAtLimit": True})
            prerender(job_id, c)
            chat(job_id, "system", f"Fast mode: {c['id']} reached its review limit with {left} issue{'' if left == 1 else 's'} left; carrying on (the final review sees the whole film)")
            return True
        set_({"state": "failed", "open": len(res.last["bad"])} if res.end == "limit" else {"state": STATE[res.end]})
        if res.end == "passed":
            prerender(job_id, c)
        return res.end == "passed"

    queue = list(chunks)

    async def worker() -> None:
        while queue and not aborted(job_id):
            await run_chunk(queue.pop(0))
    await asyncio.gather(*(worker() for _ in range(max(1, min(CONFIG["builders"], len(chunks))))))
    if not await cast_task:   # the cast gate paused for the user; built segments are kept
        return False
    if broken:
        return fail(job_id, "producing", broken[0])
    j = load(job_id)
    if j.get("needs"):
        return pause(job_id)
    failed = [(k, v) for k, v in (j["pipeline"].get("chunks") or {}).items() if v.get("state") != "passed"]
    if failed:
        chat(job_id, "system", f"{len(failed)} part{'s' if len(failed) > 1 else ''} didn't pass shot review: {', '.join(f'{k} ({v.get('state')})' for k, v in failed)}. Please take a look and decide")
        return pause(job_id)
    # 4) assemble (after the background renders of passed segments, so their frames are reused, not redrawn)
    pipe(job_id, lambda p: p.update(phase="assemble"))
    await wait_prerenders(job_id)
    return await step(job_id, "producing", "assemble", {}, ["out/video.mp4"], "done")
