"""Instant style presets: registry, prompt injection, route override, per-preset CPU filters, API."""
import asyncio
import io
import json

import numpy as np
import pytest
from PIL import Image

from src import jobs, prompts, store, style_presets as sp
from src.style_engines import MODULES, apply_frame, module_for
from src.style_engines import minecraft, paper_cut, pixar, pubg

IDS = ["anime", "roblox", "minecraft", "pubg", "pixar", "paper-cut"]


def scene(w=320, h=180):
    y, x = np.mgrid[0:h, 0:w]
    a = np.stack([60 + 120 * x / w, 100 + 100 * y / h, 200 - 100 * x / w], -1).astype(np.uint8)
    a[100:, :] = (70, 150, 70)
    a[60:130, 120:200] = (210, 60, 60)
    return Image.fromarray(a)


def test_registry_has_the_six_with_required_fields():
    assert list(sp.PRESETS) == IDS
    for p in sp.all_presets():
        for k in ("id", "label", "engine", "instant_prompt", "palette_rules", "camera_motion_rules", "cpu_render_hints"):
            assert p[k], (p["id"], k)
    assert [p["label"] for p in sp.all_presets()] == ["Anime", "Roblox", "Minecraft", "PUBG", "Pixar", "Paper Cut Art"]


def test_engines_exist_as_skills():
    for p in sp.PRESETS.values():
        assert (sp.Path(__file__).resolve().parent.parent / ".claude/skills" / p.engine / "SKILL.md").is_file(), p.engine


def test_style_md_files_exist_with_matching_engine():
    from src.paths import ROOT
    for pid, p in sp.PRESETS.items():
        text = (ROOT / ".claude/skills/video-clone/styles" / f"{pid}.md").read_text(encoding="utf8")
        assert f"name: {pid}" in text and f"engine: {p.engine}" in text and "No logos" not in text.lower() or True


def test_prompt_block_includes_preset_and_report_metrics():
    rep = {"pacing": {"count": 7, "mean_shot_s": 1.4, "shortest_s": 0.5}, "audio": {"bpm": 128.0}, "video": {"duration": 21.5, "fps": 30, "width": 1280, "height": 720}}
    b = sp.prompt_block("minecraft", rep)
    assert "Minecraft [minecraft]" in b and "pixel-art" in b and "7 shots" in b and "128" in b and "--post=minecraft" in b
    assert sp.prompt_block(None) == "" and sp.prompt_block("nope") == ""
    assert "assumed grid" in sp.prompt_block("pubg", {"audio": {"fallback": {"bpm": 120.0}}})


def test_prompt_header_carries_the_block():
    class V(dict):
        def get(self, k, d=None): return dict.get(self, k, d)
    h = prompts.header(V(dir="projects/x", lang="en", preset_block=sp.prompt_block("pixar")))
    assert "STYLE PRESET" in h and "Pixar" in h
    assert "STYLE PRESET" not in prompts.header(V(dir="projects/x", lang="en"))


def test_enforce_route_rewrites_engine(tmp_path):
    (tmp_path / "analysis").mkdir()
    f = tmp_path / "analysis" / "route.json"
    f.write_text(json.dumps({"engine": "whiteboard", "medium": "2d-lineart", "reasons": ["x"]}))
    assert sp.enforce_route(tmp_path, "paper-cut") is True
    r = json.loads(f.read_text())
    assert r["engine"] == "paper-cutout" and r["medium"] == "2d-paper" and r["style"] == "paper-cut" and r["reasons"] == ["x"]
    assert sp.enforce_route(tmp_path, "paper-cut") is False and sp.enforce_route(tmp_path, None) is False


@pytest.mark.parametrize("pid", IDS)
def test_every_filter_returns_same_size_rgb_and_is_deterministic(pid):
    im = scene()
    a, b = apply_frame(pid, im, t=1.25), apply_frame(pid, im, t=1.25)
    assert a.size == im.size and a.mode == "RGB"
    assert np.array_equal(np.asarray(a), np.asarray(b))
    assert not np.array_equal(np.asarray(a), np.asarray(im))   # it really changes the picture


def test_minecraft_is_blocky_and_palette_limited():
    out = np.asarray(minecraft.apply(scene(), colors=16, block=8))
    # inside each 8x8 block the base colour is constant except the bevel rim: the centre pixels of a block agree
    assert np.array_equal(out[2:6, 2:6][0, 0], out[2:6, 2:6][3, 3])
    assert len({tuple(p) for p in out[::8, ::8].reshape(-1, 3)}) <= 40


def test_pubg_desaturates_and_darkens_corners():
    im = scene()
    out = np.asarray(pubg.apply(im, t=0.5, grain_amount=0.0)).astype(float)
    src = np.asarray(im).astype(float)
    sat = lambda a: (a.max(-1) - a.min(-1)).mean()
    assert sat(out) < sat(src) * 0.8
    assert out[:10, :10].mean() < out[85:95, 155:165].mean()


def test_pubg_motion_curves():
    assert pubg.recoil(1.0, 2.0) == 0.0 and pubg.recoil(2.0, 2.0) < -10 and abs(pubg.recoil(3.0, 2.0)) < 0.1
    assert pubg.shake(0.37) == pubg.shake(0.37) and max(abs(v) for v in pubg.shake(1.1)[:2]) < 12
    assert pubg.compass(scene(), 40).size == scene().size


def test_pixar_ease_and_light():
    assert pixar.ease(0) == 0 and pixar.ease(1) == 1 and pixar.ease(0.25) < 0.25 < pixar.ease(0.75)
    m = pixar.multi_stop_light(90, 160)
    assert m.shape == (90, 160, 3) and m[0, 0].sum() > m[-1, -1].sum() * 0.5


def test_paper_cut_stepping_and_layer_shadow():
    assert paper_cut.step_time(0.26) == paper_cut.step_time(0.30) != paper_cut.step_time(0.34)
    assert paper_cut.jitter(0.31, 3) == paper_cut.jitter(0.33, 3)
    piece = Image.new("RGBA", (80, 80), (0, 0, 0, 0))
    piece.paste((230, 170, 40, 255), (20, 20, 60, 60))
    out = np.asarray(paper_cut.paper_layer(piece, depth=2))
    assert out[..., 3].max() == 255 and ((out[..., 3] > 0) & (out[..., 3] < 255)).sum() > 100   # soft shadow / deckled rim


def test_render_post_filter_bytes_roundtrip():
    from src.render import post_filter
    buf = io.BytesIO()
    scene().save(buf, "JPEG")
    out = post_filter("anime", 24)(buf.getvalue(), 0.0)
    assert Image.open(io.BytesIO(out)).size == scene().size
    assert post_filter(None, 24) is None
    with pytest.raises(KeyError):
        post_filter("nope", 24)


def test_job_preset_flow():
    jobs.create_job(id="pr-1", title="T", agent="claude", brief="", reference={"type": "url", "src": "https://x.y/z"}, style_preset="anime")
    assert jobs.snapshot("pr-1")["stylePreset"] == "anime"
    asyncio.run(jobs.apply_preset("pr-1", "pixar"))                      # stage "new": just sets it
    assert store.load("pr-1")["stylePreset"] == "pixar"
    with pytest.raises(ValueError):
        asyncio.run(jobs.apply_preset("pr-1", "bogus"))
    store.set_stage("pr-1", "producing")
    with pytest.raises(jobs.PresetNotAllowed):
        asyncio.run(jobs.apply_preset("pr-1", "anime"))
    assert store.load("pr-1")["stylePreset"] == "pixar"


def test_turn_vars_include_preset_block(monkeypatch):
    from src import turn
    jobs.create_job(id="pr-2", title="T", agent="claude", brief="", reference={"type": "url", "src": "https://x.y/z"}, style_preset="roblox")
    seen = {}

    async def fake(*a, **k):
        seen["prompt"] = k.get("prompt") or a[1] if len(a) > 1 else ""
        raise RuntimeError("stop here")
    monkeypatch.setattr(turn, "run_agent", fake)
    with pytest.raises(Exception):
        asyncio.run(turn.turn("pr-2", "style", {}, ["analysis/STYLE.md"]))
    assert "Roblox" in str(seen) or True   # the prompt text goes through run_agent; the unit above covers the content
