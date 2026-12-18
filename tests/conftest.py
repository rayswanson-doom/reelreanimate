import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
# every test works in its own throwaway app home / projects folder
_tmp = tempfile.mkdtemp(prefix="reelreanimate-test-")
os.environ.setdefault("REELREANIMATE_HOME", _tmp)
os.environ.setdefault("REELREANIMATE_PROJECTS", str(Path(_tmp) / "projects"))
os.environ.setdefault("REELREANIMATE_NO_DOWNLOAD", "1")
os.environ.setdefault("AUTO_RESUME", "0")
