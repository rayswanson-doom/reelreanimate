"""analyze.py as the server runs it: env injection (frozen layout), missing-audio fallback, non-ASCII paths, structured failures."""
import asyncio
import json
import shutil
import subprocess
import sys

import pytest

from src import diag, jobs, runtime_bootstrap as rb, store
from src.paths import SCRIPTS

pytestmark = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs ffmpeg")
pytest.importorskip("cv2")


def make(path, secs=3, audio=False, size="320x240"):
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=duration={secs}:size={size}:rate=12"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={secs}", "-shortest", "-c:a", "aac"]
    subprocess.run([*cmd, "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def analyze(src, out, env=None):
    import os
    e = {**os.environ, "PYTHONIOENCODING": "utf-8", "HOME": str(out.parent), **(env or {})}
    return subprocess.run([sys.executable, str(SCRIPTS / "analyze.py"), str(src), "--out", str(out), "--no-cache"], capture_output=True, text=True,
                          encoding="utf-8", env=e, timeout=300)


def test_tool_env_injects_bin_dir_and_binaries(tmp_path, monkeypatch):
    for n in ("ffmpeg", "ffprobe", "yt-dlp"):
        (tmp_path / (n + rb.EXE)).write_text("x")
    monkeypatch.setattr(rb, "search_dirs", lambda: [tmp_path])
    monkeypatch.setattr(rb, "FROZEN", True)
    env, ov = rb.tool_env({"PATH": "/usr/bin"})
    assert env["PATH"].startswith(str(tmp_path))
    assert env["FFMPEG_BINARY"].startswith(str(tmp_path)) and env["FFPROBE_BINARY"].startswith(str(tmp_path)) and env["YTDLP_BINARY"].startswith(str(tmp_path))
    assert env["REELREANIMATE_FROZEN"] == "1" and "FFMPEG_BINARY" in ov and env["PYTHONIOENCODING"] == "utf-8"


def test_missing_audio_track_gets_fallback_grid(tmp_path):
    src = make(tmp_path / "silent.mp4", audio=False)
    r = analyze(src, tmp_path / "out")
    assert r.returncode == 0, r.stderr
    rep = json.loads((tmp_path / "out" / "report.json").read_text(encoding="utf-8"))
    assert rep["audio"]["present"] is False and rep["audio"]["fallback"]["bpm"] == 120.0
    assert len(rep["audio"]["fallback"]["beats"]) >= 5
    assert rep["pacing"]["count"] >= 1   # a static clip is one shot, never zero


def test_audio_without_librosa_uses_numpy_fallback(tmp_path):
    src = make(tmp_path / "tone.mp4", audio=True)
    r = analyze(src, tmp_path / "out")
    assert r.returncode == 0, r.stderr
    rep = json.loads((tmp_path / "out" / "report.json").read_text(encoding="utf-8"))
    assert rep["audio"]["present"] is True and "error" not in rep["audio"], rep["audio"]


def test_very_short_clip(tmp_path):
    r = analyze(make(tmp_path / "tiny.mp4", secs=1, audio=True, size="160x120"), tmp_path / "out")
    assert r.returncode == 0, r.stderr
    assert json.loads((tmp_path / "out" / "report.json").read_text(encoding="utf-8"))["pacing"]["count"] >= 1


def test_non_ascii_paths(tmp_path):
    d = tmp_path / "видео 日本語"
    d.mkdir()
    src = make(d / "клип.mp4")
    r = analyze(src, d / "анализ")
    assert r.returncode == 0, r.stderr[-1500:]
    assert (d / "анализ" / "report.json").is_file()


def test_unreadable_file_reports_structured_error(tmp_path):
    bad = tmp_path / "bad.mp4"
    bad.write_bytes(b"this is not a video")
    r = analyze(bad, tmp_path / "out")
    assert r.returncode == 2
    line = next(l for l in r.stderr.splitlines() if l.startswith("ANALYZE_ERROR "))
    j = json.loads(line.split(" ", 1)[1])
    assert j["code"] == "probe_failed" and "ffprobe could not read" in j["message"]


def test_missing_tool_is_actionable(tmp_path):
    src = make(tmp_path / "v.mp4")
    r = analyze(src, tmp_path / "out", env={"PATH": "", "FFMPEG_BINARY": "", "FFPROBE_BINARY": "", "FFMPEG_DIR": "", "REELREANIMATE_HOME": str(tmp_path / "nohome")})
    assert r.returncode == 2 and "tool_missing" in r.stderr and "/api/doctor" in r.stderr


def test_server_records_full_diagnostics_on_failure(tmp_path):
    jobs.create_job(id="diag-1", title="T", agent="claude", brief="", reference={"type": "file", "src": "inputs/reference.mp4"})
    (store.dir_of("diag-1") / "inputs" / "reference.mp4").write_bytes(b"garbage")
    from src import preprod
    assert asyncio.run(preprod.analyze("diag-1")) is False
    j = store.load("diag-1")
    assert j["stage"] == "error" and j["failed"] == "analyzing"
    assert "analyze.py" in j["error"] and "ffprobe could not read" in j["error"]
    d = j["errorDetail"]
    assert d["returncode"] == 2 and d["structured"]["code"] == "probe_failed" and d["cmd"] and d["cwd"] and "PYTHONIOENCODING" in d["env"]
    assert "ANALYZE_ERROR" in d["stderrTail"]
    events = [json.loads(l) for l in store.events_file("diag-1").read_text(encoding="utf8").splitlines()]
    res = [e for e in events if e["type"] == "tool_result"]
    assert res and res[-1]["ok"] is False and res[-1]["returncode"] == 2 and res[-1]["stderrTail"]
