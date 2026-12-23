"""Jobs: one folder per video under projects/<id>/, job.json is the state. The server owns the stage machine; agents only write
the files in CONTRACT.md. A step advances only when its output files exist.

    new -> analyzing -> styling -> planning -> plan_review <-> replanning         preprod.py
        -> [approve: required inputs must be provided or waived]                  inputs.py
        -> producing:  setup -> cast gate || shot line -> assemble                production.py, cast.py
        -> critiquing: final panel <-> revising                                   final.py
        -> done   (needs_user items never trigger a revise: they pause the job and ask the user)

This file is the server's API over all of that: the user's actions, each one run as the project's single flow (runner.py),
plus the project list and snapshot.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
from pathlib import Path
from typing import Any

from . import runner
from .final import final_panel
from .inputs import align_if_ready_with_notice, open_inputs, required_inputs
from .paths import PROJECTS, ROOT
from .preprod import flush_notes, from_analysis, from_style, pre_production
from .prerender import stop_prerenders
from .production import production
from . import style_presets
from .runner import active, run
from .store import (DEFAULT_QUALITY, QUALITIES, ROUND_RANGE, WORK_STAGES, chat, clean_rounds, dir_of, disk_warning, jpath, list_files, load, now,
                    one_of, pipe, preset_rounds, quality_of, read_json, read_text, recent_log, rounds, save, update)
from .turn import step

REFERENCE_EXTS = [".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".mpg", ".mpeg"]
PRE_PLAN = ["new", "analyzing", "styling", "styled", "planning", "replanning"]   # notes allowed while busy here
ROUND_KEYS = ("castRounds", "chunkRounds", "finalRounds")
busy = active   # a flow is running for this project (runner.py allows one at a time)


def is_video_name(name: str) -> bool:
    return Path(name).suffix.lower() in REFERENCE_EXTS


def cancel(job_id: str) -> None:
    """Stop the project's flow and every process it started; background renders queued behind them do not start either."""
    runner.cancel(job_id)
    stop_prerenders(job_id)


stop_all = runner.stop_all


# ---------- projects ----------
def readable_jobs() -> list[str]:
    """Projects whose job.json can be read; a broken one is reported and skipped instead of stopping the server from starting."""
    out = []
    for d in sorted(os.listdir(PROJECTS)) if PROJECTS.exists() else []:
        if not jpath(d).exists():
            continue
        try:
            load(d)
            out.append(d)
        except (OSError, ValueError) as e:
            print(f"skipping project {d}: job.json unreadable ({e})")
    return out


def list_jobs() -> list[dict]:
    out = []
    for d in readable_jobs():
        j, p = load(d), dir_of(d)
        thumb = "out/check/style_1.jpg" if (p / "out/check/style_1.jpg").exists() else "analysis/sheet_1fps.jpg" if (p / "analysis/sheet_1fps.jpg").exists() else None
        out.append({"id": j["id"], "title": (read_json(p / "plan.json") or {}).get("title") or j["title"], "stage": j["stage"], "agent": j.get("agent"),
                    "updatedAt": j.get("updatedAt"), "needs": len(j.get("needs") or []), "thumb": thumb})
    return sorted(out, key=lambda x: x.get("updatedAt") or "", reverse=True)


def snapshot(job_id: str) -> dict[str, Any]:
    """Everything the UI needs for one project, read straight from the contract files."""
    d = dir_of(job_id)
    job = {**load(job_id), "log": list(recent_log(job_id))}

    def lst(sub: str, rx: str) -> list[str]:
        return list_files(job_id, sub, rx)
    plan = read_json(d / "plan.json")
    return {
        "job": job, "brief": read_text(d / "brief.md"), "report": read_json(d / "analysis/report.json"), "styleMd": read_text(d / "analysis/STYLE.md"),
        "route": read_json(d / "analysis/route.json"), "plan": plan, "storyboard": read_text(d / "STORYBOARD.md"), "assetsMd": read_text(d / "assets/ASSETS.md"),
        "checks": lst("out/check", r"\.(jpg|png)$")[:24], "video": "out/video.mp4" if (d / "out/video.mp4").exists() else None,
        "critique": read_json(d / "out/check/critique.json"), "styleDistance": read_json(d / "out/check/style_distance.json"),
        "cast": {"sheets": lst("out/check/cast", r"sheet[^/]*\.(jpg|png)$")[:8], "review": read_json(d / "out/check/cast/review.json")},
        "shots": lst("out/check/shots", r"_sheet\.(jpg|png)$")[:60], "production": read_json(d / "build/production.json"),
        "lyrics": read_json(d / "analysis/lyrics/subs.json"), "requiredInputs": required_inputs(job_id, plan, job),
        "stylePreset": job.get("stylePreset"), "rounds": {"values": rounds(job_id), "defaults": preset_rounds(quality_of(job)), **ROUND_RANGE}, "quality": quality_of(job), "inputs": lst("inputs", r".")}


def project_title(title: str | None, brief: str, lang: str = "en") -> str:
    name = (title or "").strip() or next((l.strip() for l in brief.splitlines() if l.strip()), "") or "Untitled"
    return name[:40]


def create_job(*, id: str, title: str, agent: str, brief: str, reference: dict, lang: str = "en", settings: dict | None = None, quality: str = DEFAULT_QUALITY,
               style_preset: str | None = None) -> dict:
    d = dir_of(id)
    (d / "inputs").mkdir(parents=True, exist_ok=True)
    (d / "analysis").mkdir(parents=True, exist_ok=True)
    (d / "brief.md").write_text(brief or "", encoding="utf8")
    job = {"id": id, "title": title, "agent": agent, "lang": lang, "reference": reference, "settings": settings or {}, "quality": quality, "stylePreset": style_preset, "stage": "new",
           "sessionId": None, "sessions": {}, "createdAt": now(), "chat": [], "log": [], "needs": [], "waived": [], "pipeline": {}}
    save(job)
    return job


def set_rounds(job_id: str, data: dict) -> dict:
    clean = clean_rounds(data)

    def go(x: dict) -> None:
        s = dict(x.get("settings") or {})
        for k, v in clean.items():
            if v is None:
                s.pop(k, None)
            else:
                s[k] = v
        x["settings"] = s
    update(job_id, go)
    return snapshot(job_id)


RANK = {"fast": 0, "standard": 1, "fine": 2}
QUALITY_NAME = {"fast": "Fast", "standard": "Standard", "fine": "Fine"}


def set_quality(job_id: str, q: Any) -> dict[str, bool]:
    """Mid-production it applies from the next check. A finished film moved to a stricter mode goes back to the final review."""
    if q not in QUALITIES:
        raise ValueError(f"quality must be one of {', '.join(QUALITIES)}")
    j = load(job_id)
    frm = quality_of(j)
    if frm == q:
        return {"upgrade": False}
    upgrade = RANK[q] > RANK[frm] and j["stage"] == "done" and not busy(job_id) and (dir_of(job_id) / "out/video.mp4").exists()
    update(job_id, lambda x: x.update(quality=q))
    chat(job_id, "system", f"Quality upgraded to {QUALITY_NAME[q]}: the film goes back to the final review under the new bar and is fixed from here." if upgrade
         else f"Quality set to {QUALITY_NAME[q]}; it applies from the next check.")
    return {"upgrade": upgrade}


def sweep_temp_jobs() -> None:
    """A crash between writing job.json's temp file and renaming it leaves job.json.<pid>.tmp behind."""
    for d in os.listdir(PROJECTS) if PROJECTS.exists() else []:
        try:
            for f in dir_of(d).iterdir():
                if re.match(r"^job\.json\.\d+\.tmp$", f.name):
                    f.unlink(missing_ok=True)
        except OSError:
            pass


def recover_orphans() -> list[str]:
    """On startup nothing is running, so a job still marked as working was cut off by a restart: say so."""
    sweep_temp_jobs()
    cut = []
    for d in readable_jobs():
        if load(d)["stage"] not in WORK_STAGES:
            continue
        cut.append(d)

        def go(x: dict) -> None:
            x["failed"], x["stage"] = x["stage"], "error"
            x["error"] = "The server restarted and this turn was cut off (it may have changed some files). Click \"Retry this step\" to continue from the current files."
            x["chat"].append({"role": "system", "text": "This turn was cut off by a server restart.", "ts": now()})
        update(d, go)
    return cut


def auto_resume(ids: list[str], gap_s: float = 5.0) -> list[asyncio.Task]:
    """After a restart, pick the interrupted jobs up again (staggered so they do not all launch agents at once)."""
    async def one(i: int, job_id: str) -> None:
        await asyncio.sleep((i + 1) * gap_s)
        if load(job_id)["stage"] != "error":
            return   # the user already did something with it
        chat(job_id, "system", "Resuming this step automatically after the server restart.")
        try:
            await retry(job_id)
        except Exception as e:  # noqa: BLE001
            print("auto-resume", job_id, e)
    return [asyncio.ensure_future(one(i, j)) for i, j in enumerate(ids)]


# ---------- the user's actions (each one is the project's single flow) ----------
def start(job_id: str):
    return run(job_id, lambda: from_analysis(job_id))


async def message(job_id: str, text: str, meta: dict | None = None):
    meta = meta or {}
    j = load(job_id)
    tagged = f"[Shot {meta['shot']}] {text}" if meta.get("shot") else f"[{float(meta['time']):.1f} s] {text}" if meta.get("time") is not None else text
    chat(job_id, "user", tagged, **{k: v for k, v in meta.items() if k in ("shot", "time", "attachments", "notes") and v is not None})
    # chat attachments: the agent gets their paths (images are opened with Read and treated as part of the message)
    att = [p for p in meta.get("attachments") or [] if re.match(r"^inputs/attachments/[^/\\]+$", p)]
    if att:
        tagged += "\n\nFiles the user attached (open images with Read and treat them as part of this message):\n" + "\n".join(
            f"- {os.path.relpath(dir_of(job_id) / p, ROOT).replace(os.sep, '/')}" for p in att)
    # before the plan exists: every later step re-reads brief.md; if the plan is already being written, replan once it is done
    if j["stage"] in PRE_PLAN:
        with open(dir_of(job_id) / "brief.md", "a", encoding="utf8") as fh:
            fh.write(f"\n\nAddition (the user added this before the plan was finished): {tagged}\n")
        if j["stage"] in ("planning", "replanning"):
            update(job_id, lambda x: x.update(pendingNotes=(x.get("pendingNotes") or []) + [tagged]))
        return None
    return await run(job_id, lambda: note_flow(job_id, j, tagged))


async def note_flow(job_id: str, j: dict, tagged: str):
    if j["stage"] == "plan_review" or (j["stage"] == "error" and one_of(j.get("failed"), "planning", "replanning", "styling")):
        if not await step(job_id, "replanning", "replan", {"message": tagged}, ["plan.json"], "plan_review"):
            return False
        return await flush_notes(job_id)
    # paused (or failed) before there is a film: the note goes back into the production line, not into "revise the film"
    pre = one_of((j.get("pipeline") or {}).get("phase"), "setup", "cast", "shots", "assemble")
    if pre and (j["stage"] == "needs_input" or (j["stage"] == "error" and one_of(j.get("failed"), "producing", "revising"))):
        return await production_note(job_id, tagged)
    if j["stage"] in ("done", "needs_input") or (j["stage"] == "error" and one_of(j.get("failed"), "producing", "revising", "critiquing")):
        if await step(job_id, "revising", "revise", {"message": tagged, "round": "user"}, ["out/video.mp4", "out/check/fixes.json"]):
            await final_panel(job_id)


async def production_note(job_id: str, msg: str):
    j, d = load(job_id), dir_of(job_id)
    pl = j.get("pipeline") or {}
    ph = pl.get("phase")
    update(job_id, lambda x: x.update(needs=[], error=None, failed=None))
    has_cast = bool((read_json(d / "build/production.json") or {}).get("characters"))
    if has_cast and (ph == "cast" or (pl.get("cast") and not pl["cast"].get("pass"))):
        rv = read_json(d / "out/check/cast/review.json") or {}
        pipe(job_id, lambda p: p.update(cast={"round": 0, "pass": False, **(p.get("cast") or {}), "state": "fixing"}))
        if not await step(job_id, "producing", "cast_fix", {"issues": rv.get("issues") or [], "round": "user", "message": msg}, ["out/check/cast/sheet.jpg", "out/check/cast/fixes.json"]):
            return
        pipe(job_id, lambda p: p.update(cast={"round": 0, "pass": False}))   # the gate starts over with fresh rounds
    elif ph == "shots":
        def go(x: dict) -> None:
            x["userNote"] = msg
            for c in (x["pipeline"].get("chunks") or {}).values():
                if c.get("state") != "passed":
                    c.update(state="queued", round=0, fixFirst=True)
        update(job_id, go)
    if await production(job_id):
        await final_panel(job_id)


def snapshot_engine(job_id: str) -> dict | None:
    """Freeze the engine at approval: the render uses this snapshot, so improving a skill never changes a job mid-flight."""
    eng = (read_json(dir_of(job_id) / "analysis/route.json") or {}).get("engine")
    if not eng:
        return None
    src, dst = ROOT / ".claude" / "skills" / eng, dir_of(job_id) / "build" / "engine" / eng
    if not src.exists():
        return None
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("node_modules", ".git"))
    info = {"engine": eng, "frozenAt": now(), "path": os.path.relpath(dst, ROOT).replace(os.sep, "/")}
    (dst / "SNAPSHOT.json").write_text(json.dumps(info, indent=1), encoding="utf8")
    return info


class InputsOpen(Exception):
    code = 409

    def __init__(self, open_: list[dict]) -> None:
        super().__init__("Required inputs are still open: " + ", ".join(r.get("label") or r["id"] for r in open_))
        self.open = open_


async def approve(job_id: str):
    open_ = open_inputs(job_id)
    if open_:
        raise InputsOpen(open_)
    return await run(job_id, lambda: approve_flow(job_id))


async def approve_flow(job_id: str):
    await align_if_ready_with_notice(job_id)   # lyrics pasted before the music arrived: time them now, before anything is built

    def go(j: dict) -> None:
        j["approvedAt"] = now()
        j["approvedPlanVersion"] = (read_json(dir_of(job_id) / "plan.json") or {}).get("version")
        j["engineSnapshot"] = snapshot_engine(job_id)
        j["pipeline"] = {}
        # keep the per-character conversations from pre-production so those agents continue with what they made
        j["sessions"] = {k: v for k, v in (j.get("sessions") or {}).items() if k.startswith("cast-")} if not j.get("approvedAtPrev") else {}
        j["approvedAtPrev"] = True
        j["needs"], j["userNote"], j["critiqueRounds"] = [], None, 0
    update(job_id, go)
    disk_warning(job_id)
    chat(job_id, "system", "Plan approved. Production: characters -> parts built and reviewed as they finish -> assembly -> final review")
    if await production(job_id, fresh=True):
        await final_panel(job_id)


def retry(job_id: str):
    return run(job_id, lambda: retry_flow(job_id))


async def retry_flow(job_id: str):
    j = load(job_id)
    f = j.get("failed")
    update(job_id, lambda x: x.update(retryPending=True))
    if f == "analyzing":
        return await from_analysis(job_id)
    if f == "styling":
        return await from_style(job_id)
    if f == "planning":
        return await pre_production(job_id)
    if f == "replanning":
        last = next((c["text"] for c in reversed(j["chat"]) if c.get("role") == "user"), "Please tidy up the plan")
        return await step(job_id, "replanning", "replan", {"message": last}, ["plan.json"], "plan_review")
    if f == "producing" or j["stage"] == "needs_input":
        if await production(job_id):
            await final_panel(job_id)
        return None
    if f in ("critiquing", "revising"):
        return await final_panel(job_id)
    return None


def resume(job_id: str):
    """Resume after the user provided what was asked (or waived it)."""
    return run(job_id, lambda: resume_flow(job_id))


async def resume_flow(job_id: str):
    j = load(job_id)
    update(job_id, lambda x: x.update(needs=[]))
    if (dir_of(job_id) / "out/video.mp4").exists() and (j.get("pipeline") or {}).get("phase") == "final":
        return await final_panel(job_id)
    if await production(job_id):
        await final_panel(job_id)


def accept(job_id: str):
    """The user looked at what the reviewers flagged and accepts it as is: mark the gate passed and keep going."""
    return run(job_id, lambda: accept_flow(job_id))


async def accept_flow(job_id: str):
    j = load(job_id)
    pl = j.get("pipeline") or {}
    ph = "cast" if pl.get("cast") and not pl["cast"].get("pass") else pl.get("phase")

    def go(x: dict) -> None:
        x.update(needs=[], error=None, failed=None)
        if ph == "cast":
            x["pipeline"]["cast"] = {"round": 0, **x["pipeline"].get("cast", {}), "pass": True, "state": "passed", "acceptedByUser": True}
        if ph == "shots":
            for c in (x["pipeline"].get("chunks") or {}).values():
                if c.get("state") != "passed":
                    c.update(state="passed", acceptedByUser=True)
        x["chat"].append({"role": "system", "text": "You accepted the current characters; continuing with the shots." if ph == "cast" else "You accepted the current shots; continuing with assembly.", "ts": now()})
    update(job_id, go)
    if ph == "final" or j["stage"] == "done":
        return
    if await production(job_id):
        await final_panel(job_id)


def critique(job_id: str):
    return run(job_id, lambda: final_panel(job_id))


APPLY_STAGES = PRE_PLAN + ["plan_review", "error"]   # before approval: after that the film is already being built


class PresetNotAllowed(Exception):
    code = 409


async def apply_preset(job_id: str, preset_id: str | None):
    """One-click preset at any point before approval. Sets it for every later agent prompt; when a plan already exists it is
    replanned in that style (analysis/route.json is rewritten first so the engine matches)."""
    if preset_id is not None and not style_presets.get(preset_id):
        raise ValueError(f"unknown style preset: {preset_id}")
    j = load(job_id)
    if j["stage"] not in APPLY_STAGES or (j["stage"] == "error" and not one_of(j.get("failed"), "analyzing", "styling", "planning", "replanning")):
        raise PresetNotAllowed("The style can only be changed before the plan is approved.")
    update(job_id, lambda x: x.update(stylePreset=preset_id))
    p = style_presets.get(preset_id)
    if not p:
        chat(job_id, "system", "Style preset cleared.")
        return None
    style_presets.enforce_route(dir_of(job_id), preset_id)
    if j["stage"] == "plan_review":
        return await message(job_id, f"Switch the whole film to the {p.label} style preset: {p.instant_prompt} Keep the story and the reference's timing.")
    chat(job_id, "system", f"{p.label} style preset applied; the next steps will use it.")
    return None
