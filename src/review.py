"""The review -> fix loop every gate runs (each character, the cast as a whole, each segment, the final panel).

A fresh reviewer looks, needs_user items pause, a clean review passes, otherwise the fixer works on what was found, until
the project's round limit, where the job stops and asks the user instead of looping.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Generic, TypeVar

R = TypeVar("R")


@dataclass
class LoopResult(Generic[R]):
    end: str      # passed | needs | limit | error | handoff
    round: int
    last: R | None


async def review_fix(*, review: Callable[[int], Awaitable[R | None]], verdict: Callable[[R, int], str],
                     limit: Callable[[R, int], float], fix: Callable[[R, int], Awaitable[str]]) -> LoopResult[R]:
    """review(round) -> result or None when the review turn failed; verdict -> passed|needs|fix;
    limit is read every round (a changed setting applies next round); fix -> ok|error|handoff."""
    rnd = 0
    while True:
        rnd += 1
        r = await review(rnd)
        if r is None:
            return LoopResult("error", rnd, None)
        v = verdict(r, rnd)
        if v != "fix":
            return LoopResult(v, rnd, r)
        if rnd >= limit(r, rnd):
            return LoopResult("limit", rnd, r)
        f = await fix(r, rnd)
        if f != "ok":
            return LoopResult(f, rnd, r)


def blocker_free(rv: dict[str, Any]) -> bool:
    """A review passes when nothing it lists is a blocker (polish items are handed on, they never hold the line).
    Reviews without severities fall back to their own pass flag."""
    issues = rv.get("issues") or []
    if issues and all(x.get("severity") for x in issues):
        return not any(x.get("severity") != "polish" for x in issues)
    return bool(rv.get("pass"))


def shared_items(fx: Any) -> list[dict]:
    """Items in a fixes file the fixer could not do alone because they live in a shared file (rig, cast, common assets)."""
    items = fx if isinstance(fx, list) else (fx or {}).get("fixes") or [] if isinstance(fx, dict) else []
    return [x for x in items if x and x.get("status") == "shared"]
