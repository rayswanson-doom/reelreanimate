"""Scaffold an engine project from a skill's template (replaces the old new_project.sh + `npm install`).

    python -m src.engine_setup <skill-dir> <project-dir> [--keep-demo]

p5 and p5.brush (painted-animation, crayon-storybook) are plain browser scripts. They are looked up in ``vendor/`` (shipped
in the exe), then in the user cache, and otherwise fetched once from the npm CDN. The crayon build of p5.brush is the stock
file with stroke darkening turned off (what patch_brush.mjs did on `npm install`).
"""
from __future__ import annotations

import os
import re
import shutil
import sys
import urllib.request
from pathlib import Path

from . import cdp
from .paths import VERSION, bundle_root, user_data_dir

P5 = ("p5", "2.3.3", "lib/p5.min.js")
BRUSH = ("p5.brush", "2.2.3", "dist/p5.brush.js")
CDN = "https://cdn.jsdelivr.net/npm/{pkg}@{ver}/{file}"


def vendored(pkg: str, ver: str, file: str) -> Path:
    """Path of a library file, fetching it into the user cache if it is not shipped."""
    for base in (bundle_root() / "vendor", user_data_dir() / "vendor"):
        p = base / pkg / file
        if p.is_file():
            return p
    dest = user_data_dir() / "vendor" / pkg / file
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(CDN.format(pkg=pkg, ver=ver, file=file), headers={"User-Agent": f"ReelReanimate/{VERSION}"})
    with urllib.request.urlopen(req, timeout=60) as r, open(dest.with_suffix(".part"), "wb") as f:   # noqa: S310 (fixed https URL)
        shutil.copyfileobj(r, f)
    os.replace(dest.with_suffix(".part"), dest)
    return dest


def crayon_patch(text: str) -> str:
    out = re.sub(r"DARKEN_THRESHOLD\s*=\s*0\.7", "DARKEN_THRESHOLD=9.0", text)
    if out == text:
        print("crayon patch: DARKEN_THRESHOLD not found (p5.brush changed); crayon colours may darken", file=sys.stderr)
    return out


def install_p5(target: Path, brush: bool = True, crayon: bool = False) -> None:
    """Lay the libraries out where studio.html expects them (node_modules/p5/lib/p5.min.js ...), no Node involved."""
    p5 = target / "node_modules" / "p5" / "lib" / "p5.min.js"
    p5.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(vendored(*P5), p5)
    if brush:
        d = target / "node_modules" / "p5.brush" / "dist"
        d.mkdir(parents=True, exist_ok=True)
        src = vendored(*BRUSH)
        shutil.copyfile(src, d / "p5.brush.js")
        if crayon:
            (d / "p5.brush.crayon.js").write_text(crayon_patch(src.read_text(encoding="utf8")), encoding="utf8")


def scaffold(skill_dir: Path, target: Path, keep_demo: bool = False) -> int:
    skill_dir, target = Path(skill_dir), Path(target)
    if (target / "studio.html").exists():
        print(f"error: {target} already has a studio.html; not overwriting", file=sys.stderr)
        return 1
    target.mkdir(parents=True, exist_ok=True)
    shutil.copytree(skill_dir / "template", target, dirs_exist_ok=True, ignore=shutil.ignore_patterns("node_modules", "out", "__pycache__"))
    (target / "assets").mkdir(exist_ok=True)
    (target / "out" / "check").mkdir(parents=True, exist_ok=True)
    studio = target / "studio.html"
    html = studio.read_text(encoding="utf8")
    if not keep_demo:   # the demo is an example, not a template: unhook it so the new video starts clean
        studio.write_text(html.replace('<script src="src/scenes/demo.js"></script>', ""), encoding="utf8")
        html = studio.read_text(encoding="utf8")
    if "node_modules/p5/" in html:
        try:
            install_p5(target, brush="node_modules/p5.brush/" in html, crayon="p5.brush.crayon.js" in html)
        except OSError as e:
            print(f"MISSING: p5 libraries ({e}). Connect to the internet once, or place them in {user_data_dir() / 'vendor'}", file=sys.stderr)
            return 1
    ff = shutil.which("ffmpeg")
    print("ffmpeg", "ok" if ff else "MISSING: ffmpeg (the app downloads it on first start; see /api/doctor)")
    try:
        print("chrome", cdp.find_browser())
    except cdp.BrowserNotFound:
        print("MISSING: Chrome or Edge (install one, or pass --chrome=<path> to render.py)")
    print(f"== ready: {target}")
    return 0


def main(argv: list[str] | None = None) -> int:
    a = sys.argv[1:] if argv is None else argv
    pos = [x for x in a if not x.startswith("--")]
    if len(pos) != 2:
        print("usage: python -m src.engine_setup <skill-dir> <project-dir> [--keep-demo]", file=sys.stderr)
        return 2
    return scaffold(Path(pos[0]), Path(pos[1]), "--keep-demo" in a)


if __name__ == "__main__":
    sys.exit(main())
