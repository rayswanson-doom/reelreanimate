"""Build dist/ReelReanimate (one-dir) with PyInstaller and prove it works: start the exe and wait for /api/health.

    python build_exe.py                 build (+ web UI if npm is present and web/dist is missing) and verify
    python build_exe.py --onefile       single-file variant
    python build_exe.py --verify-only   just start the existing build and check /api/health

Run it on Windows for a Windows exe: PyInstaller cannot cross-compile (the GitHub Actions workflow does this).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EXE = "ReelReanimate.exe" if os.name == "nt" else "ReelReanimate"


def sh(cmd: list[str], **kw) -> None:
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, **kw)


def build_web() -> None:
    if (ROOT / "web/dist/index.html").is_file():
        return
    npm = shutil.which("npm")
    if not npm:
        print("WARNING: web/dist is missing and npm is not installed: the exe will serve the API only. "
              "Build the UI first (cd web && npm ci && npm run build) or use CI.", file=sys.stderr)
        return
    sh([npm, "ci"], cwd=ROOT / "web")
    sh([npm, "run", "build"], cwd=ROOT / "web")


def exe_path(onefile: bool) -> Path:
    return ROOT / "dist" / EXE if onefile else ROOT / "dist" / "ReelReanimate" / EXE


def verify(onefile: bool, port: int = 4399, timeout: float = 90.0) -> None:
    exe = exe_path(onefile)
    if not exe.is_file():
        raise SystemExit(f"missing {exe}")
    env = {**os.environ, "PORT": str(port), "REELREANIMATE_HOME": str(ROOT / "build" / "verify-home"), "REELREANIMATE_NO_DOWNLOAD": "1", "AUTO_RESUME": "0"}
    p = subprocess.Popen([str(exe), "--no-browser"], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        end, body = time.time() + timeout, None
        while time.time() < end and body is None:
            if p.poll() is not None:
                raise SystemExit(f"exe exited early ({p.returncode}):\n{p.stdout.read()}")
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2) as r:   # noqa: S310
                    body = json.loads(r.read())
            except OSError:
                time.sleep(0.5)
        if not body or not body.get("ok"):
            raise SystemExit("exe did not answer /api/health in time")
        doc = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/doctor", timeout=30).read())   # noqa: S310
        print("OK /api/health", body, "| doctor keys:", sorted(doc))
    finally:
        p.terminate()
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.kill()


def main() -> None:
    onefile = "--onefile" in sys.argv
    if "--verify-only" not in sys.argv:
        build_web()
        env = {**os.environ, **({"ONEFILE": "1"} if onefile else {})}
        sh([sys.executable, "-m", "PyInstaller", "ReelReanimate.spec", "--noconfirm", "--clean"], cwd=ROOT, env=env)
    verify(onefile)


if __name__ == "__main__":
    main()
