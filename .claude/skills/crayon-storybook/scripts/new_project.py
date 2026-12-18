"""Scaffold a project from this engine's template:  python <this file> <project-dir> [--keep-demo]"""
import os, sys
d = os.path.dirname(os.path.abspath(__file__))
for _ in range(8):
    if os.path.isfile(os.path.join(d, "src", "engine_setup.py")):
        sys.path.insert(0, d)
        break
    d = os.path.dirname(d)
from src.engine_setup import scaffold
from pathlib import Path

if __name__ == "__main__":
    a = sys.argv[1:]
    pos = [x for x in a if not x.startswith("--")]
    if len(pos) != 1:
        sys.exit("usage: new_project.py <project-dir> [--keep-demo]")
    sys.exit(scaffold(Path(__file__).resolve().parent.parent, Path(pos[0]), "--keep-demo" in a))
