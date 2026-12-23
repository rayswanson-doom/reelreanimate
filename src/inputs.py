"""Required inputs (lyrics, product photos, logos...) and lyric timing.

plan.required_inputs: [{ id, kind: lyrics|audio|image|text|other, label, why }]. Satisfied by a file in inputs/ (or the aligned
lyrics), or waived by the user. Approval is blocked while any is open, so production never runs without them.
"""
from __future__ import annotations

import asyncio
import os
import re
from pathlib import Path
from typing import Any

from .runner import spawn_tool
from .store import SCRIPTS, chat, dir_of, load, log, python_cmd, read_json, read_text, update
from .runtime_bootstrap import tool_env
from .paths import ROOT

AUDIO_RX = re.compile(r"\.(mp3|m4a|wav|aac|flac|ogg|opus|mp4|mov|webm)$", re.I)


def required_inputs(job_id: str, plan: dict | None, job: dict) -> list[dict]:
    d = dir_of(job_id)
    files = [f.name for f in (d / "inputs").iterdir()] if (d / "inputs").exists() else []
    out = []
    for r in (plan or {}).get("required_inputs") or []:
        status = "missing"
        given = [f for f in (job.get("provided") or {}).get(r["id"], []) if (d / f).exists()]
        if r["id"] in (job.get("waived") or []):
            status = "waived"
        elif given:
            status = "provided"   # uploaded for this item from the web app
        elif r.get("kind") == "lyrics" and ((d / "inputs" / "lyrics.txt").exists() or (d / "analysis" / "lyrics" / "subs.lrc").exists()
                                            or any(f.lower().endswith(".lrc") for f in files)):
            status = "provided"
        elif r.get("file") and (d / r["file"]).exists():
            status = "provided"
        elif r.get("kind") != "lyrics" and any((r.get("match") or r["id"]).lower() in f.lower() for f in files):
            status = "provided"
        out.append({**r, "status": status, "files": given})
    return out


def open_inputs(job_id: str) -> list[dict]:
    return [r for r in required_inputs(job_id, read_json(dir_of(job_id) / "plan.json"), load(job_id)) if r["status"] == "missing"]


def waive(job_id: str, input_id: str) -> None:
    def go(j: dict) -> None:
        j["waived"] = sorted(set((j.get("waived") or []) + [input_id]))
        j["needs"] = [n for n in (j.get("needs") or []) if n.get("input") != input_id]
    update(job_id, go)


def unwaive(job_id: str, input_id: str) -> None:
    update(job_id, lambda j: j.update(waived=[x for x in (j.get("waived") or []) if x != input_id]))


def music_file(job_id: str) -> str | None:
    """The song to time lyrics against: the plan's music file, else a file uploaded for an audio item, else any audio in inputs/."""
    d = dir_of(job_id)
    plan, job = read_json(d / "plan.json") or {}, load(job_id)
    mf = (plan.get("music") or {}).get("file")
    if mf and (d / mf).exists():
        return mf
    for r in plan.get("required_inputs") or []:
        if r.get("kind") == "audio":
            for f in (job.get("provided") or {}).get(r["id"], []):
                if AUDIO_RX.search(f) and (d / f).exists():
                    return f
    if (d / "inputs").exists():
        for f in sorted((d / "inputs").iterdir()):
            if AUDIO_RX.search(f.name) and not re.match(r"reference\.", f.name, re.I):
                return f"inputs/{f.name}"
    return None


async def save_lyrics(job_id: str, text: str) -> dict[str, Any]:
    """The user pastes lyrics -> inputs/lyrics.txt -> timed against the plan's music section -> analysis/lyrics/subs.lrc."""
    d = dir_of(job_id)
    (d / "inputs").mkdir(parents=True, exist_ok=True)
    (d / "inputs" / "lyrics.txt").write_text(text.strip() + "\n", encoding="utf8")
    plan = read_json(d / "plan.json") or {}
    m = plan.get("music") or {}
    song = music_file(job_id)
    out = d / "analysis" / "lyrics"
    out.mkdir(parents=True, exist_ok=True)
    if not song:
        log(job_id, {"type": "text", "text": "Lyrics saved; they will be timed as soon as the music arrives"})
        return {"ok": True, "aligned": False}
    args = [str(SCRIPTS / "align_lyrics.py"), str(d / song), str(d / "inputs" / "lyrics.txt"), "--out", str(out / "subs.lrc")]
    sec = m.get("section") or {}
    if sec.get("start_s") is not None and not re.search("clip", song, re.I):
        args += ["--start", str(sec["start_s"]), "--end", str(sec.get("end_s"))]
    log(job_id, {"type": "tool", "name": "align_lyrics.py", "detail": f"timing: {song}"})
    py = python_cmd()
    try:
        p = await spawn_tool(job_id, py[0], [*py[1:], *args], cwd=str(ROOT), env=tool_env()[0])
        so, _ = await p.communicate()
    except OSError as e:
        log(job_id, {"type": "error", "text": f"Lyric timing failed: could not start Python ({e})"})
        return {"ok": False, "aligned": False}
    ok = p.returncode == 0
    first = next((l for l in so.decode("utf8", errors="replace").splitlines() if l.startswith("lines")), "")
    log(job_id, {"type": "text" if ok else "error", "text": f"Lyrics timed: {first}" if ok else "Lyric timing failed"})
    if ok:
        update(job_id, lambda j: j.update(needs=[n for n in (j.get("needs") or []) if n.get("kind") != "lyrics"]))
    return {"ok": ok, "aligned": ok, "report": first}


async def align_if_ready(job_id: str) -> dict | None:
    """Lyrics pasted before the music arrived are only text: time them as soon as there is audio."""
    d = dir_of(job_id)
    if not (d / "inputs" / "lyrics.txt").exists() or (d / "analysis" / "lyrics" / "subs.lrc").exists() or not music_file(job_id):
        return None
    return await save_lyrics(job_id, read_text(d / "inputs" / "lyrics.txt") or "")


async def with_align_notice(job_id: str, coro: Any) -> dict | None:
    """Every failed alignment ends in a chat line, so the person who can act on it knows it happened."""
    try:
        r = await coro
        if r and not r.get("ok"):
            chat(job_id, "system", "Lyrics could not be timed; the run continues, and pasting them again later will retry the alignment")
        return r
    except Exception as e:  # noqa: BLE001
        chat(job_id, "system", f"Lyrics could not be timed ({e}); the run continues, and pasting them again later will retry the alignment")
        return None


def align_if_ready_with_notice(job_id: str):
    return with_align_notice(job_id, align_if_ready(job_id))


def provide_input(job_id: str, input_id: str, saved: list[str]) -> bool:
    """Files uploaded for one required input: remember which item they answer, so any file name counts. A .txt for a lyrics
    item is taken as the lyric text. Lyric timing (about a minute) runs in the background."""
    d = dir_of(job_id)
    r = next((x for x in (read_json(d / "plan.json") or {}).get("required_inputs") or [] if x.get("id") == input_id), None)
    if not r or not saved:
        return False

    def go(j: dict) -> None:
        j["provided"] = {**(j.get("provided") or {}), input_id: saved}
        j["waived"] = [x for x in (j.get("waived") or []) if x != input_id]
    update(job_id, go)
    txt = next((f for f in saved if f.lower().endswith(".txt")), None) if r.get("kind") == "lyrics" else None
    text = read_text(d / txt) if txt and not re.search(r"(^|/)lyrics\.txt$", txt, re.I) else None
    asyncio.ensure_future(with_align_notice(job_id, save_lyrics(job_id, text) if text and text.strip() else align_if_ready(job_id)))
    return True
