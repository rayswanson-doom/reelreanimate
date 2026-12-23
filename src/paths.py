"""Where things live: source tree, PyInstaller bundle (``sys._MEIPASS`` / ``_internal``) and the writable workspace.

Agents run with the workspace as their working directory and read ``.claude/skills/...`` from it, so a frozen build
copies the bundled skills into a per-user folder on first run (and again when the app version changes).
"""
from __future__ import annotations

import hashlib
import os
import shutil
import sys
from pathlib import Path

APP_NAME = "ReelReanimate"
VERSION = "0.1.0"
FROZEN = bool(getattr(sys, "frozen", False))


def bundle_root() -> Path:
    """Read-only app resources: the repo root in development, the PyInstaller data dir when frozen."""
    if FROZEN:
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent / "_internal"))
    return Path(__file__).resolve().parent.parent


def user_data_dir() -> Path:
    """%LOCALAPPDATA%\\ReelReanimate on Windows, ~/.local/share/ReelReanimate elsewhere (override: REELREANIMATE_HOME)."""
    if os.environ.get("REELREANIMATE_HOME"):
        return Path(os.environ["REELREANIMATE_HOME"])
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / APP_NAME
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / APP_NAME


def bin_dir() -> Path:
    return user_data_dir() / "bin"


def secrets_path() -> Path:
    return Path(os.environ.get("REELREANIMATE_SECRETS") or Path.home() / ".reelreanimate" / "secrets.json")


def web_dir() -> Path | None:
    """Prebuilt static UI (web/dist), if present."""
    d = bundle_root() / "web" / "dist"
    return d if (d / "index.html").is_file() else None


def _signature(*roots: Path) -> str:
    """Fingerprint of the bundled files (path, size, mtime): changes with every new build, stable within one."""
    h = hashlib.sha1(VERSION.encode())
    for root in roots:
        if root.is_file():
            st = root.stat(); h.update(f"{root.name}:{st.st_size}:{st.st_mtime_ns}".encode())
        elif root.is_dir():
            for f in sorted(root.rglob("*")):
                if f.is_file() and "__pycache__" not in f.parts:
                    st = f.stat(); h.update(f"{f.relative_to(root).as_posix()}:{st.st_size}:{st.st_mtime_ns}".encode())
    return h.hexdigest()


def _sync_skills(src: Path, dst: Path, extras: tuple[tuple[Path, Path], ...] = ()) -> None:
    """Copy the bundled skills (and src/, CLAUDE.md) into the writable workspace, again whenever the build changed.
    Keyed on a content fingerprint, not only VERSION, so a new exe never runs stale scripts from an older workspace."""
    marker = dst.parent / ".skills-version"
    sig = _signature(src, *(s for s, _ in extras))
    if marker.exists() and marker.read_text().strip() == sig and dst.exists():
        return
    for s, d in ((src, dst), *extras):
        if not s.exists():
            continue
        if d.is_dir():
            shutil.rmtree(d)
        elif d.exists():
            d.unlink()
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(s, d) if s.is_dir() else shutil.copy2(s, d)
    marker.write_text(sig)


def workspace() -> Path:
    """Writable folder the agents work in: contains ``.claude/skills`` and ``projects/``."""
    if not FROZEN and not os.environ.get("REELREANIMATE_WORKSPACE"):
        return bundle_root()
    ws = Path(os.environ.get("REELREANIMATE_WORKSPACE") or user_data_dir() / "workspace")
    ws.mkdir(parents=True, exist_ok=True)
    skills_src = bundle_root() / ".claude" / "skills"
    if skills_src.is_dir() and ws != bundle_root():
        _sync_skills(skills_src, ws / ".claude" / "skills",
                     tuple((bundle_root() / e, ws / e) for e in ("src", "CLAUDE.md")))
    return ws


ROOT = workspace()
PROJECTS = Path(os.environ["REELREANIMATE_PROJECTS"]).resolve() if os.environ.get("REELREANIMATE_PROJECTS") else ROOT / "projects"
SKILL = ".claude/skills/video-clone"
SCRIPTS = ROOT / ".claude" / "skills" / "video-clone" / "scripts"
