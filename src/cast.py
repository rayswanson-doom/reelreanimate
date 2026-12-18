"""The cast gate: every character is reviewed and fixed before any shot review counts.

Several characters, each in its own file -> one reviewer + fixer pair per character, all at once; then one line-up check.
One character, or everything in one file -> the serial gate.
"""
from __future__ import annotations

import asyncio
from typing import Any

from .review import blocker_free, review_fix, shared_items
from .store import chat, collect_needs, dir_of, pause, pipe, preset, read_json, rounds, set_stage
from .turn import TurnResult, fail, turn

RESULT = {"error": "error", "needs": "needs", "passed": "passed", "limit": "failed", "handoff": "shared"}
STATE = {"error": "error", "needs": "needs_user", "passed": "passed", "limit": "failed", "handoff": "waiting_shared"}


async def cast_gate(job_id: str, prev: dict) -> bool:
    d = dir_of(job_id)
    prod = read_json(d / "build" / "production.json") or {}
    chars = [c for c in prod.get("characters") or [] if c and c.get("id") and c.get("file") and c.get("sheet")]
    files = {c["file"] for c in chars}
    parallel = len(chars) > 1 and len(files) == len(chars) and all((d / c["sheet"]).exists() for c in chars)
    if (prev.get("cast") or {}).get("pass"):
        return True
    if not (prod.get("characters") or []):   # no cast: nothing to review
        pipe(job_id, lambda p: p.update(cast={"round": 0, "pass": True, "state": "passed"}))
        return True
    if not parallel:
        return await cast_serial(job_id, prev)

    def set_c(cid: str, v: dict) -> None:
        def go(p: dict) -> None:
            cast = p["cast"]
            cast["chars"] = cast.get("chars") or {}
            cast["chars"][cid] = {**(cast["chars"].get(cid) or {"state": "queued", "round": 0}), **v}
        pipe(job_id, go)

    pc = prev.get("cast") or {}
    keep: dict[str, dict] = pc.get("chars") or {} if pc.get("mode") == "parallel" else {}   # resuming: characters that passed stay passed
    pipe(job_id, lambda p: p.update(cast={"round": 0, "pass": False, "state": "reviewing", "mode": "parallel",
                                          "chars": {c["id"]: keep[c["id"]] if keep.get(c["id"], {}).get("state") == "passed" else {"state": "queued", "round": 0} for c in chars}}))
    chat(job_id, "system", f"Characters: reviewing and fixing {len(chars)} character{'s' if len(chars) > 1 else ''} in parallel")
    shared: list[dict] = []
    broken: list[TurnResult] = []   # the first failed agent turn is reported as itself, not as "didn't pass review"

    async def one(c: dict, recheck: bool = False) -> str:
        review_file = d / "out" / "check" / "cast" / f"review_{c['id']}.json"
        # resuming a character that stopped at its round limit: its last review is still current, so fix those issues first
        reuse = not recheck and keep.get(c["id"], {}).get("state") == "failed" and review_file.exists()

        async def review(rnd: int):
            set_c(c["id"], {"state": "reviewing", "round": rnd})
            if not (rnd == 1 and reuse):
                r = await turn(job_id, "cast_qa", {"round": rnd, "character": c}, [f"out/check/cast/review_{c['id']}.json"], session="fresh", who=f"cast-qa-{c['id']}")
                if not r.ok:
                    broken.append(r)
                    return None
            return read_json(review_file) or {}

        async def fix(rv: dict, rnd: int) -> str:
            set_c(c["id"], {"state": "fixing"})
            f = await turn(job_id, "cast_fix", {"issues": rv.get("issues") or [], "round": rnd, "character": c, "rigFiles": prod.get("rig_files") or []},
                           [c["sheet"], f"out/check/cast/fixes_{c['id']}.json"], session=f"cast-{c['id']}", who=f"cast-{c['id']}")
            if not f.ok:
                broken.append(f)
                return "error"
            sh = shared_items(read_json(d / "out" / "check" / "cast" / f"fixes_{c['id']}.json"))
            if not sh:
                return "ok"
            shared.extend({**x, "character": c["id"]} for x in sh)
            return "handoff"

        res = await review_fix(
            review=review,
            verdict=lambda rv, _r: "needs" if collect_needs(job_id, rv.get("needs_user"), f"cast-qa-{c['id']}") else "passed" if blocker_free(rv) else "fix",
            limit=lambda _rv, _r: rounds(job_id)["castRounds"] + (1 if reuse else 0),   # a reused review is not a round
            fix=fix)
        if res.end == "limit" and not preset(job_id)["pauseAtLimit"]:   # fast mode: carry on, the issues stay listed
            set_c(c["id"], {"state": "passed", "issues": len((res.last or {}).get("issues") or []), "acceptedAtLimit": True})
            return "passed"
        set_c(c["id"], {"state": "failed", "issues": len((res.last or {}).get("issues") or [])} if res.end == "limit" else {"state": STATE[res.end]})
        return RESULT[res.end]

    async def first(c: dict) -> str:
        return "passed" if keep.get(c["id"], {}).get("state") == "passed" else await one(c)
    res_list: list[str] = list(await asyncio.gather(*(first(c) for c in chars)))
    if broken:
        return fail(job_id, "producing", broken[0])
    if "needs" in res_list:
        return pause(job_id)
    k = 0
    while shared and k < rounds(job_id)["castRounds"]:   # skeleton changes: one director turn, then re-check who asked
        k += 1
        pipe(job_id, lambda p: p["cast"].update(state="fixing"))
        f = await turn(job_id, "cast_fix", {"issues": list(shared), "round": "shared", "shared": True}, ["out/check/cast/sheet.jpg"], who="director")
        if not f.ok:
            return fail(job_id, "producing", f)
        shared.clear()
        res_list = list(await asyncio.gather(*(one(c, True) if res_list[i] in ("passed", "shared") else _const(res_list[i]) for i, c in enumerate(chars))))
        if broken:
            return fail(job_id, "producing", broken[0])
        if "needs" in res_list:
            return pause(job_id)
    if any(x != "passed" for x in res_list):
        names = [c.get("name") or c["id"] for c, x in zip(chars, res_list) if x != "passed"]
        n = rounds(job_id)["castRounds"]
        pipe(job_id, lambda p: p["cast"].update(state="failed", round=n))
        chat(job_id, "system", f"Characters: {', '.join(names)} still not passing after {n} rounds. Please check the character sheets and decide")
        return pause(job_id)
    # every character passed on its own -> one line-up check across them, then the serial gate handles anything it finds
    pipe(job_id, lambda p: p["cast"].update(state="reviewing", lineup=True))
    r = await turn(job_id, "cast_qa", {"round": "lineup", "lineup": True}, ["out/check/cast/review.json"], session="fresh", who="cast-qa")
    if not r.ok:
        return fail(job_id, "producing", r)
    rv = read_json(d / "out" / "check" / "cast" / "review.json") or {}
    if collect_needs(job_id, rv.get("needs_user"), "cast-qa"):
        return pause(job_id)
    if blocker_free(rv):
        pipe(job_id, lambda p: p["cast"].update(**{"pass": True, "state": "passed"}))
        chat(job_id, "system", "Characters passed (each one on its own, then side by side)")
        return True
    return await cast_serial(job_id, {"cast": {"round": 0, "pass": False}}, rv)


async def _const(v: str) -> str:
    return v


async def cast_serial(job_id: str, prev: dict, first_review: dict | None = None) -> bool:
    """The whole cast as one: one reviewer, the director fixes. first_review: the line-up check already reviewed, go straight to fixing."""
    d = dir_of(job_id)
    if (prev.get("cast") or {}).get("pass"):
        return True
    pipe(job_id, lambda p: p.update(cast={"round": 0, "pass": False}))
    broken: list[TurnResult] = []
    pending = [first_review] if first_review else []

    async def review(rnd: int):
        pipe(job_id, lambda p: p["cast"].update(round=rnd, state="reviewing"))
        if pending:
            return pending.pop()
        r = await turn(job_id, "cast_qa", {"round": rnd}, ["out/check/cast/review.json"], session="fresh", who="cast-qa")
        if not r.ok:
            broken.append(r)
            return None
        return read_json(d / "out" / "check" / "cast" / "review.json") or {}

    async def fix(rv: dict, rnd: int) -> str:
        pipe(job_id, lambda p: p["cast"].update(state="fixing"))
        f = await turn(job_id, "cast_fix", {"issues": rv.get("issues") or [], "round": rnd}, ["out/check/cast/sheet.jpg", "out/check/cast/fixes.json"], who="director")
        if not f.ok:
            broken.append(f)
            return "error"
        return "ok"

    res = await review_fix(review=review,
                           verdict=lambda rv, _r: "needs" if collect_needs(job_id, rv.get("needs_user"), "cast-qa") else "passed" if blocker_free(rv) else "fix",
                           limit=lambda _rv, _r: rounds(job_id)["castRounds"], fix=fix)
    if res.end == "error":
        return fail(job_id, "producing", broken[0])
    if res.end == "needs":
        return pause(job_id)
    if res.end == "limit" and not preset(job_id)["pauseAtLimit"]:
        pipe(job_id, lambda p: p["cast"].update(**{"pass": True, "state": "passed", "acceptedAtLimit": True}))
        chat(job_id, "system", f"Fast mode: characters had {res.round} review rounds with issues left; carrying on")
        return True
    if res.end == "limit":
        pipe(job_id, lambda p: p["cast"].update(state="failed"))
        chat(job_id, "system", f"Characters still not passing after {res.round} rounds. Please check the character sheets and decide")
        set_stage(job_id, "needs_input")
        return False
    pipe(job_id, lambda p: p["cast"].update(**{"pass": True, "state": "passed"}))
    chat(job_id, "system", f"Characters passed (round {res.round})")
    return True
