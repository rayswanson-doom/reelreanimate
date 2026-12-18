"""The JSON files agents write and the server decides on (CONTRACT.md), checked when the turn that wrote them ends.

Only the fields the server reads are checked, extra fields are fine. A broken file goes back to the agent that wrote it
(turn.py) instead of being read as {}: an empty review would fail the gate, an empty plan would build nothing.
"""
from __future__ import annotations

import json
import re
from typing import Any, Callable

Check = Callable[[Any, str], list[str]]


def kind(v: Any) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "boolean"
    if isinstance(v, (int, float)):
        return "number"
    if isinstance(v, str):
        return "string"
    if isinstance(v, list):
        return "array"
    return "object"


def is_(want: str) -> Check:
    return lambda v, at: [] if kind(v) == want else [f"{at}: expected {want}, got {kind(v)}"]


string, number, boolean = is_("string"), is_("number"), is_("boolean")


def either(*cs: Check) -> Check:
    def check(v: Any, at: str) -> list[str]:
        results = [c(v, at) for c in cs]
        return [] if any(not r for r in results) else results[0]
    return check


def arr(item: Check, min: int = 0) -> Check:  # noqa: A002 - mirrors the schema vocabulary
    def check(v: Any, at: str) -> list[str]:
        if not isinstance(v, list):
            return is_("array")(v, at)
        if len(v) < min:
            return [f"{at}: needs at least {min} item{'s' if min > 1 else ''}"]
        return [p for i, x in enumerate(v) for p in item(x, f"{at}[{i}]")]
    return check


def obj(fields: dict[str, Check], required: tuple[str, ...] | list[str] = ()) -> Check:
    def check(v: Any, at: str) -> list[str]:
        if kind(v) != "object":
            return is_("object")(v, at)
        out = [f"{at}.{k}: missing" for k in required if v.get(k) is None and k not in v]
        for k, c in fields.items():
            if k in v:
                out += c(v[k], f"{at}.{k}")
        return out
    return check


def nul(v: Any, at: str) -> list[str]:
    return [] if v is None else [f"{at}: expected null"]


need = obj({"issue": string}, ["issue"])
issue = obj({"issue": string, "severity": string}, ["issue"])


def review(v: Any, at: str) -> list[str]:
    p = obj({"pass": boolean, "issues": arr(issue), "needs_user": arr(need),
             "shots": arr(obj({"id": string, "pass": boolean, "issues": arr(issue)}, ["id"]))})(v, at)
    if p:
        return p
    # a verdict is required: an empty review would read as "failed, nothing to fix"
    if isinstance(v.get("pass"), bool) or isinstance(v.get("issues"), list) or isinstance(v.get("shots"), list):
        return []
    return [f'{at}: needs "pass", "issues" or "shots"']


fix = obj({"status": string, "issue": string})
fixes = either(arr(fix), obj({"fixes": arr(fix)}, ["fixes"]))

SCHEMAS: list[tuple[re.Pattern[str], Check]] = [
    (re.compile(r"(^|/)analysis/route\.json$"), obj({"engine": string, "style": string})),
    (re.compile(r"(^|/)plan\.json$"), obj({
        "title": string, "version": either(number, string),
        "characters": arr(obj({"id": string, "name": string, "file": string}, ["id"])),
        "assets": arr(obj({"id": string, "status": string})),
        "required_inputs": arr(obj({"id": string, "kind": string, "label": string, "file": string, "match": string}, ["id", "kind"])),
        "music": obj({"file": string}),
    })),
    (re.compile(r"(^|/)build/production\.json$"), obj({
        "chunks": arr(obj({"id": string, "shots": arr(string, min=1)}, ["id", "shots"]), min=1),
        "characters": arr(obj({"id": string, "name": string, "file": string, "sheet": string}, ["id"])),
        "rig_files": arr(string),
    }, ["chunks"])),
    (re.compile(r"(^|/)out/check/critique\.json$"), obj({"must_fix": arr(either(nul, obj({"issue": string}, ["issue"]))), "needs_user": arr(need)})),
    (re.compile(r"(^|/)(review(_[^/]+)?|[^/]+\.review)\.json$"), review),
    (re.compile(r"(^|/)(fixes(_[^/]+)?|[^/]+\.fixes)\.json$"), fixes),
]


def check_file(rel: str, text: str) -> list[str]:
    """Problems with one agent-written file (project-relative path); [] when it is fine. Any .json must at least parse."""
    try:
        v = json.loads(text[1:] if text[:1] == "﻿" else text)
    except ValueError as e:
        return [f"{rel}: not valid JSON ({e})"]
    for rx, c in SCHEMAS:
        if rx.search(rel):
            return c(v, rel)
    return []
