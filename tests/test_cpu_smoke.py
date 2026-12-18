"""CPU smoke test: scaffold a real engine project (pixel-art), render one second with software GL and encode with
libx264, then check the MP4 with ffprobe. Skipped where Chrome/Edge or ffmpeg is missing."""
import json
import shutil
import subprocess
import sys

import pytest

from src import cdp, engine_setup
from src.paths import ROOT

pytestmark = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="needs ffmpeg")
try:
    cdp.find_browser()
except cdp.BrowserNotFound:
    pytestmark = pytest.mark.skip(reason="needs Chrome or Edge")


def test_render_one_second_on_cpu(tmp_path):
    proj = tmp_path / "p"
    assert engine_setup.scaffold(ROOT / ".claude/skills/pixel-art", proj, keep_demo=True) == 0
    out = subprocess.run([sys.executable, "-m", "src.render", f"--project={proj}", "--clip", "--range=0:1", "--out=out/smoke.mp4"],
                         cwd=ROOT, capture_output=True, text=True, timeout=300)
    assert out.returncode == 0, out.stderr[-2000:]
    mp4 = proj / "out" / "smoke.mp4"
    assert mp4.stat().st_size > 1000
    probe = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(mp4)], text=True))
    v = probe["streams"][0]
    assert v["codec_name"] == "h264" and v["width"] >= 480 and float(v.get("duration") or 1) > 0.5
