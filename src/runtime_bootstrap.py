"""RuntimeBootstrap: make sure the external tools exist before the first job, and report on them for /api/doctor.

Looks for ffmpeg/ffprobe/yt-dlp in this order: next to the exe (bundled), %LOCALAPPDATA%\\ReelReanimate\\bin, PATH.
When something is missing on Windows and the machine is online, it downloads static builds into the bin folder (no admin
rights, nothing installed system-wide). Also checks for chrome.exe/msedge.exe, the `claude` CLI and secrets.json.
Everything here is best-effort: a failed download is reported by /api/doctor, it never stops the server from starting.
"""
from __future__ import annotations

import asyncio
import os
import platform
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

from . import agents, cdp
from .paths import FROZEN, VERSION, bin_dir, bundle_root, secrets_path

EXE = ".exe" if os.name == "nt" else ""
FFMPEG_ZIP = os.environ.get("FFMPEG_URL") or "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
YTDLP_URL = os.environ.get("YTDLP_URL") or "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe"
TOOLS = ("ffmpeg", "ffprobe", "yt-dlp")
state: dict[str, Any] = {"downloading": None, "errors": {}}


def search_dirs() -> list[Path]:
    dirs = []
    if FROZEN:
        dirs += [Path(sys.executable).parent / "bin", bundle_root() / "bin"]
    dirs.append(bin_dir())
    return dirs


def find_tool(name: str) -> str | None:
    """Path of a tool, or None. The bin folders win over PATH so a downloaded build is the one that gets used."""
    for d in search_dirs():
        for cand in (d / (name + EXE), d / name):
            if cand.is_file():
                return str(cand)
    return shutil.which(name)


def version_of(path: str, flag: str = "-version") -> str | None:
    try:
        out = subprocess.run([path, flag], capture_output=True, text=True, timeout=15).stdout.strip().splitlines()
        return out[0][:120] if out else None
    except (OSError, subprocess.SubprocessError):
        return None


def use_bin_dir() -> None:
    """Put the bin folders on PATH for this process and every child (agents, render, yt-dlp calls)."""
    add = [str(d) for d in search_dirs() if d.is_dir()]
    if add:
        os.environ["PATH"] = os.pathsep.join(add + [os.environ.get("PATH", "")])


def write_shims() -> None:
    """`reelpy` lets agents run Python scripts on a machine with no Python: the frozen exe re-enters itself with --py."""
    if not FROZEN or os.name != "nt":
        return
    d = bin_dir()
    d.mkdir(parents=True, exist_ok=True)
    body = f'@echo off\r\n"{sys.executable}" --py %*\r\n'
    for n in ("reelpy.cmd", "python.cmd", "python3.cmd"):
        p = d / n
        if not p.exists() or p.read_text() != body:
            p.write_text(body)


def download(url: str, dest: Path, timeout: int = 120) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": f"ReelReanimate/{VERSION}"})
    with urllib.request.urlopen(req, timeout=timeout) as r, open(tmp, "wb") as f:   # noqa: S310 (fixed https URLs)
        shutil.copyfileobj(r, f)
    os.replace(tmp, dest)


def install_ffmpeg() -> None:
    zpath = bin_dir() / "ffmpeg.zip"
    download(FFMPEG_ZIP, zpath, timeout=600)
    with zipfile.ZipFile(zpath) as z:
        for n in z.namelist():
            base = Path(n).name
            if base in ("ffmpeg.exe", "ffprobe.exe"):
                (bin_dir() / base).write_bytes(z.read(n))
    zpath.unlink(missing_ok=True)


def install_missing() -> dict[str, str]:
    """Download what is missing (Windows only: elsewhere the package manager is the right tool). Returns errors by tool."""
    errors: dict[str, str] = {}
    if platform.system() != "Windows" or os.environ.get("REELREANIMATE_NO_DOWNLOAD") == "1":
        return errors
    todo = [t for t in TOOLS if not find_tool(t)]
    try:
        if "ffmpeg" in todo or "ffprobe" in todo:
            state["downloading"] = "ffmpeg"
            install_ffmpeg()
    except Exception as e:  # noqa: BLE001
        errors["ffmpeg"] = str(e)
    try:
        if "yt-dlp" in todo:
            state["downloading"] = "yt-dlp"
            download(YTDLP_URL, bin_dir() / "yt-dlp.exe")
    except Exception as e:  # noqa: BLE001
        errors["yt-dlp"] = str(e)
    state["downloading"] = None
    state["errors"] = errors
    use_bin_dir()
    return errors


def bootstrap(download_missing: bool = True) -> dict[str, Any]:
    """Run at startup (in a thread: downloads can take a while)."""
    use_bin_dir()
    write_shims()
    if download_missing:
        install_missing()
    return doctor_sync()


def start_background() -> asyncio.Future:
    return asyncio.get_running_loop().run_in_executor(None, bootstrap)


def doctor_sync() -> dict[str, Any]:
    tools = {}
    for t in TOOLS:
        p = find_tool(t)
        tools[t] = {"ok": bool(p), "path": p, "version": version_of(p, "--version" if t == "yt-dlp" else "-version") if p else None,
                    "optional": t == "yt-dlp"}
    try:
        b = cdp.find_browser()
        browser = {"ok": True, "path": b, "name": Path(b).name}
    except cdp.BrowserNotFound as e:
        browser = {"ok": False, "path": None, "error": str(e)}
    sp = secrets_path()
    return {
        "app": {"version": VERSION, "frozen": FROZEN, "python": platform.python_version(), "platform": platform.platform(), "cpu": os.cpu_count()},
        "tools": tools, "browser": browser,
        "secrets": {"path": str(sp), "exists": sp.is_file()},
        "downloading": state["downloading"], "downloadErrors": state["errors"],
        "bin": str(bin_dir()),
    }


async def doctor(refresh: bool = False) -> dict[str, Any]:
    out = await asyncio.get_running_loop().run_in_executor(None, doctor_sync)
    out["agents"] = await agents.agent_status()
    out["ok"] = bool(out["tools"]["ffmpeg"]["ok"] and out["tools"]["ffprobe"]["ok"] and out["browser"]["ok"] and any(out["agents"].values()))
    hints = []
    if not out["tools"]["ffmpeg"]["ok"]:
        hints.append("ffmpeg is missing: connect to the internet and restart (it is downloaded automatically), or put ffmpeg.exe and ffprobe.exe in " + out["bin"])
    if not out["browser"]["ok"]:
        hints.append("Install Google Chrome or Microsoft Edge (Edge ships with Windows 10/11).")
    if not any(out["agents"].values()):
        hints.append("No agent CLI found. Install the Claude Code CLI (`claude`) and sign in, then reload this page.")
    out["hints"] = hints
    return out


def tool_env(base: dict[str, str] | None = None) -> tuple[dict[str, str], dict[str, str]]:
    """Environment for a tool subprocess (analyze.py, align_lyrics.py, renders) -> (full env, just the overrides, for the log).

    The app's bin folders go first on PATH, and FFMPEG_BINARY / FFPROBE_BINARY / YTDLP_BINARY point at the resolved files so
    scripts do not depend on PATH lookup (a frozen exe started from Explorer has a minimal PATH)."""
    env = dict(os.environ if base is None else base)
    ov: dict[str, str] = {"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    dirs = list(dict.fromkeys(str(d) for d in search_dirs() if d.is_dir()))
    if dirs:
        have = {os.path.normcase(x) for x in env.get("PATH", "").split(os.pathsep)}
        ov["PATH"] = os.pathsep.join(dirs + [x for x in env.get("PATH", "").split(os.pathsep) if x and os.path.normcase(x) not in {os.path.normcase(d) for d in dirs}])
    for var, name in (("FFMPEG_BINARY", "ffmpeg"), ("FFPROBE_BINARY", "ffprobe"), ("YTDLP_BINARY", "yt-dlp")):
        p = find_tool(name)
        if p:
            ov[var] = p
    if FROZEN:
        ov["REELREANIMATE_FROZEN"] = "1"
    env.update(ov)
    return env, {k: (v if k != "PATH" else v[:300] + ("..." if len(v) > 300 else "")) for k, v in ov.items()}
