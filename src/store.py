"""The job's files: projects/<id>/job.json is the state, logs/events.jsonl the full event log.

Everything that reads or writes them goes through here, and every write is announced on ``bus`` (the SSE stream listens).
Single-threaded asyncio: all callers run on the event loop, so plain dict access is safe.
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from .paths import PROJECTS, ROOT, SCRIPTS, secrets_path

Job = dict[str, Any]

QUALITIES = ("fast", "standard", "fine")
ROUND_KEYS = ("castRounds", "chunkRounds", "finalRounds")
DEFAULT_QUALITY = "fine"
ROUND_RANGE = {"min": 1, "max": 10}
STAGES = ("new", "analyzing", "styling", "styled", "planning", "replanning", "plan_review", "producing", "critiquing",
          "revising", "needs_input", "done", "error")
WORK_STAGES = ("analyzing", "styling", "planning", "replanning", "producing", "revising", "critiquing")


def load_secrets() -> None:
    """Optional settings/API keys from ~/.reelreanimate/secrets.json into os.environ (real env vars win)."""
    try:
        data = json.loads(secrets_path().read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return
    for k, v in data.items():
        if k not in os.environ and v is not None:
            os.environ[k] = str(v)
    if os.environ.get("FFMPEG_DIR"):
        os.environ["PATH"] = os.environ["FFMPEG_DIR"] + os.pathsep + os.environ["PATH"]


load_secrets()


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def make_config() -> dict[str, Any]:
    """CPU-laptop defaults: 2 builders, 4 agents, 2 reviews at once (configurable by env or secrets.json)."""
    fine = {"castRounds": _env_int("CAST_ROUNDS", 3), "chunkRounds": _env_int("CHUNK_ROUNDS", 3), "finalRounds": _env_int("FINAL_ROUNDS", 2)}
    return {
        **fine,
        "presets": {
            "fast": {"castRounds": 2, "chunkRounds": 2, "finalRounds": 1, "converge": 0, "pauseAtLimit": False},
            "standard": {"castRounds": 2, "chunkRounds": 3, "finalRounds": 2, "converge": 1, "pauseAtLimit": True},
            "fine": {**fine, "converge": 3, "pauseAtLimit": True},
        },
        "builders": _env_int("BUILDERS", 2),
        "maxAgentsGlobal": _env_int("MAX_AGENTS", 4),
        "maxReviews": _env_int("MAX_REVIEWS", 2),
        "overlapCast": os.environ.get("OVERLAP_CAST") == "1",
    }


CONFIG = make_config()


def python_cmd() -> list[str]:
    """Command that runs a Python script with this app's interpreter (the frozen exe re-enters itself with --py)."""
    import sys
    if getattr(sys, "frozen", False):
        return [sys.executable, "--py"]
    return [os.environ.get("PYTHON") or sys.executable]


# ---------------------------------------------------------------------------------------------------------------------
class Bus:
    """Fan-out of job/log events to SSE subscribers (one asyncio.Queue each)."""

    def __init__(self) -> None:
        self.subs: dict[str, set[asyncio.Queue]] = {}

    def subscribe(self, job_id: str) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=1000)
        self.subs.setdefault(job_id, set()).add(q)
        return q

    def unsubscribe(self, job_id: str, q: asyncio.Queue) -> None:
        self.subs.get(job_id, set()).discard(q)

    def emit(self, job_id: str, ev: dict) -> None:
        for q in list(self.subs.get(job_id, ())):
            try:
                q.put_nowait(ev)
            except asyncio.QueueFull:
                pass


bus = Bus()


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def dir_of(job_id: str) -> Path:
    return PROJECTS / job_id


def jpath(job_id: str) -> Path:
    return dir_of(job_id) / "job.json"


def quality_of(job: Job) -> str:
    return job.get("quality") if job.get("quality") in QUALITIES else "fine"


def preset(job_id: str) -> dict[str, Any]:
    return CONFIG["presets"][quality_of(load(job_id))]


def preset_rounds(q: str) -> dict[str, int]:
    return {k: CONFIG["presets"][q][k] for k in ROUND_KEYS}


def rounds(job_id: str) -> dict[str, int]:
    j = load(job_id)
    s, p = j.get("settings") or {}, CONFIG["presets"][quality_of(j)]
    return {k: s.get(k) if s.get(k) is not None else p[k] for k in ROUND_KEYS}


def clean_rounds(data: dict[str, Any] | None) -> dict[str, int | None]:
    """Validate {castRounds?, chunkRounds?, finalRounds?}: whole numbers 1-10; '' / None = back to the default."""
    out: dict[str, int | None] = {}
    for k in ROUND_KEYS:
        if not data or k not in data:
            continue
        raw = data[k]
        if raw in ("", None):
            out[k] = None
            continue
        try:
            v = float(raw)
        except (TypeError, ValueError):
            raise ValueError(f"{k} must be a whole number from {ROUND_RANGE['min']} to {ROUND_RANGE['max']}") from None
        if v != int(v) or not ROUND_RANGE["min"] <= v <= ROUND_RANGE["max"]:
            raise ValueError(f"{k} must be a whole number from {ROUND_RANGE['min']} to {ROUND_RANGE['max']}")
        out[k] = int(v)
    return out


# ---------------------------------------------------------------------------------------------------------------------
LOG_KEEP, TAIL_BYTES = 600, 1 << 20
_recent: dict[str, list[dict]] = {}
_unwritable_log: set[str] = set()


def load(job_id: str) -> Job:
    j = json.loads(jpath(job_id).read_text(encoding="utf8"))
    j["log"] = []
    return j


def save(job: Job) -> Job:
    """Atomic write (a full disk once truncated job.json mid-write), then announce on the bus."""
    recent_log(job["id"])
    job["updatedAt"] = now()
    f = jpath(job["id"])
    tmp = f.with_name(f"{f.name}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps({**job, "log": None}, indent=1, ensure_ascii=False), encoding="utf8")
        os.replace(tmp, f)
    except OSError:
        tmp.unlink(missing_ok=True)
        raise
    bus.emit(job["id"], {"type": "job", "stage": job.get("stage")})
    return job


def update(job_id: str, fn: Callable[[Job], None]) -> Job:
    j = load(job_id)
    fn(j)
    return save(j)


def events_file(job_id: str) -> Path:
    return dir_of(job_id) / "logs" / "events.jsonl"


def recent_log(job_id: str) -> list[dict]:
    """The latest LOG_KEEP events, kept in memory for the UI (job.json carries no event log)."""
    if job_id in _recent:
        return _recent[job_id]
    f = events_file(job_id)
    lst: list[dict] = []
    if f.exists():
        size = f.stat().st_size
        start = max(0, size - TAIL_BYTES)
        with open(f, "rb") as fh:
            fh.seek(start)
            raw = fh.read().decode("utf8", errors="replace").split("\n")
        for line in raw[1 if start > 0 else 0:]:
            if line.strip():
                try:
                    lst.append(json.loads(line))
                except ValueError:
                    pass
        lst = lst[-LOG_KEEP:]
    _recent[job_id] = lst
    return lst


def log(job_id: str, ev: dict) -> None:
    e = {"ts": now(), **ev}
    lst = recent_log(job_id)
    lst.append(e)
    if len(lst) > LOG_KEEP:
        del lst[: len(lst) - LOG_KEEP]
    try:
        f = events_file(job_id)
        f.parent.mkdir(parents=True, exist_ok=True)
        with open(f, "a", encoding="utf8") as fh:
            fh.write(json.dumps(e, ensure_ascii=False) + "\n")
        _unwritable_log.discard(job_id)
    except OSError:
        if job_id not in _unwritable_log:   # say so once: a full disk must not fail silently
            _unwritable_log.add(job_id)
            try:
                chat(job_id, "system", "The event log is not writable; history stays in memory only and will be lost on restart. "
                                       "Check disk space and project directory permissions.")
            except OSError:
                pass
    bus.emit(job_id, {"type": "log", "ev": e})


def touch(job_id: str) -> None:
    update(job_id, lambda j: None)


def set_stage(job_id: str, stage: str, **extra: Any) -> Job:
    return update(job_id, lambda j: j.update({"stage": stage, **extra}))


def chat(job_id: str, role: str, text: str, **extra: Any) -> Job:
    return update(job_id, lambda j: j["chat"].append({"role": role, "text": text, "ts": now(), **extra}))


def pipe(job_id: str, fn: Callable[[dict], None]) -> Job:
    def go(j: Job) -> None:
        j["pipeline"] = j.get("pipeline") or {}
        fn(j["pipeline"])
    return update(job_id, go)


def pause(job_id: str) -> bool:
    set_stage(job_id, "needs_input")
    return False


MIN_FREE_GB = 5


def disk_warning(job_id: str) -> None:
    """Renders need room (frames, previews, the encode): warn early instead of failing mid-render."""
    try:
        PROJECTS.mkdir(parents=True, exist_ok=True)
        gb = shutil.disk_usage(PROJECTS).free / 2**30
    except OSError:
        return
    if gb < MIN_FREE_GB:
        chat(job_id, "system", f"Only {gb:.1f} GB of disk left; rendering may fail midway. Free at least {MIN_FREE_GB} GB first.")


def collect_needs(job_id: str, items: list[dict] | None, source: str) -> int:
    """needs_user items from any reviewer pause the job instead of looping."""
    add = [{**n, "from": source, "at": now()} for n in (items or []) if n]
    if not add:
        return 0

    def go(j: Job) -> None:
        # a new batch from the same reviewer replaces its earlier one (the critic re-reports open items every round)
        issues = {a.get("issue") for a in add}
        j["needs"] = [x for x in (j.get("needs") or []) if x.get("from") != source and x.get("issue") not in issues] + add
    update(job_id, go)
    chat(job_id, "system", "Needs your input: " + "; ".join(str(n.get("issue")) for n in add))
    return len(add)


def read_json(p: str | os.PathLike) -> Any:
    """Parse a JSON file (a byte-order mark is fine: PowerShell writes one); None when missing or broken."""
    try:
        return json.loads(Path(p).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def read_text(p: str | os.PathLike) -> str | None:
    try:
        return Path(p).read_text(encoding="utf8")
    except OSError:
        return None


def mtime(p: str | os.PathLike) -> float:
    try:
        return os.stat(p).st_mtime
    except OSError:
        return 0.0


def one_of(v: Any, *options: str) -> bool:
    return bool(v) and v in options


def list_files(job_id: str, sub: str, pattern: str) -> list[str]:
    """Files in one folder of the project matching the regex, newest first, as project-relative paths."""
    import re
    p = dir_of(job_id) / sub
    if not p.exists():
        return []
    rx = re.compile(pattern)
    found = [(f"{sub}/{f.name}", f.stat().st_mtime) for f in p.iterdir() if rx.search(f.name)]
    return [n for n, _ in sorted(found, key=lambda x: -x[1])]
