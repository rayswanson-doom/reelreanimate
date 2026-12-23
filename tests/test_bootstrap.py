import asyncio
import os
import sys

from src import cdp, paths, runtime_bootstrap as rb


def test_doctor_shape_and_hints():
    d = asyncio.run(rb.doctor())
    for k in ("app", "tools", "browser", "agents", "hints", "ok"):
        assert k in d
    assert set(d["tools"]) == {"ffmpeg", "ffprobe", "yt-dlp"}
    assert d["app"]["version"] == paths.VERSION


def test_find_tool_prefers_bin_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(rb, "search_dirs", lambda: [tmp_path])
    f = tmp_path / ("ffmpeg" + rb.EXE)
    f.write_text("x")
    assert rb.find_tool("ffmpeg") == str(f)


def test_no_download_when_disabled(monkeypatch):
    monkeypatch.setenv("REELREANIMATE_NO_DOWNLOAD", "1")
    assert rb.install_missing() == {}


def test_launcher_py_mode_runs_script(tmp_path):
    import subprocess
    s = tmp_path / "hello.py"
    s.write_text("import sys; print('hi', sys.argv[1:])")
    out = subprocess.run([sys.executable, os.path.join(paths.ROOT, "launcher.py"), "--py", str(s), "a"], capture_output=True, text=True)
    assert out.returncode == 0 and "hi ['a']" in out.stdout


def test_workspace_resyncs_when_bundle_changes(tmp_path):
    """A new exe must replace stale analyze.py etc. in the user's workspace (the 'download produced no file' bug)."""
    from src import paths
    b = tmp_path / "bundle"; (b / ".claude/skills/video-clone/scripts").mkdir(parents=True); (b / "src").mkdir()
    (b / "CLAUDE.md").write_text("x")
    script = b / ".claude/skills/video-clone/scripts/analyze.py"; script.write_text("v1")
    (b / "src/a.py").write_text("a1")
    ws = tmp_path / "ws"; ws.mkdir()
    extras = tuple((b / e, ws / e) for e in ("src", "CLAUDE.md"))
    paths._sync_skills(b / ".claude/skills", ws / ".claude/skills", extras)
    dst = ws / ".claude/skills/video-clone/scripts/analyze.py"
    assert dst.read_text() == "v1" and (ws / "src/a.py").read_text() == "a1"
    paths._sync_skills(b / ".claude/skills", ws / ".claude/skills", extras)      # unchanged: no-op
    script.write_text("version two"); (b / "src/a.py").write_text("a2 changed")
    paths._sync_skills(b / ".claude/skills", ws / ".claude/skills", extras)
    assert dst.read_text() == "version two" and (ws / "src/a.py").read_text() == "a2 changed"
