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
