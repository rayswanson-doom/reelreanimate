# PyInstaller spec: python -m PyInstaller ReelReanimate.spec --noconfirm --clean
# One-dir build (fast start, dist/ReelReanimate/ReelReanimate.exe). paths.bundle_root() resolves sys._MEIPASS, which is
# dist/ReelReanimate/_internal for one-dir and the temp extraction dir for a one-file build (ONEFILE=1 builds that variant).
import os
from pathlib import Path
from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH)
ONEFILE = os.environ.get("ONEFILE") == "1"


def tree(rel, exclude=("__pycache__", ".pytest_cache", "node_modules", ".git")):
    """(src, dest) pairs for every file under rel, skipping caches."""
    out = []
    base = ROOT / rel
    if not base.exists():
        return out
    for p in base.rglob("*"):
        if p.is_file() and not any(x in p.parts for x in exclude) and p.suffix != ".pyc":
            out.append((str(p), str(Path(rel) / p.parent.relative_to(base))))
    return out


datas = []
for d in (".claude", "src", "web/dist", "LICENSES", "vendor"):   # src is shipped as data too: agents' project scripts import it from the workspace copy
    datas += tree(d)
for f in ("LICENSE", "THIRD_PARTY_NOTICES.md", "CLAUDE.md", "README.md"):
    if (ROOT / f).exists():
        datas.append((str(ROOT / f), "."))

hidden = (collect_submodules("uvicorn") + collect_submodules("src") + ["multipart", "python_multipart", "scipy.ndimage", "scipy.signal", "scipy.stats", "scipy.spatial.distance", "scipy.signal", "numpy", "PIL", "cv2"])

a = Analysis(
    ["launcher.py"], pathex=[str(ROOT)], datas=datas, hiddenimports=hidden, hookspath=[], runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "pandas", "pytest", "IPython", "torch"], noarchive=False,
)
pyz = PYZ(a.pure)
if ONEFILE:
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="ReelReanimate", console=True, upx=False)
else:
    exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="ReelReanimate", console=True, upx=False)
    coll = COLLECT(exe, a.binaries, a.datas, name="ReelReanimate", upx=False)
