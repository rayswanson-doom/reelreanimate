"""Instant style presets: one click sets the look of a project, at creation or any time before the plan is approved.

A preset fixes the engine (route), adds an `instant_prompt` plus palette / camera / CPU rules to every agent prompt, and names
the CPU post-filter in src/style_engines/ that `render.py --post=<id>` applies when encoding. The looks are *original 2D
approximations* of the named genres' visual language (no logos, characters or assets from any game or studio).
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .style_engines import rules_for


@dataclass(frozen=True)
class Preset:
    id: str
    label: str
    engine: str            # the skill (folder under .claude/skills/) that builds the film
    medium: str            # route.json medium
    instant_prompt: str
    palette_rules: str
    camera_motion_rules: str
    cpu_render_hints: str

    def public(self) -> dict[str, Any]:
        return asdict(self)


_BASE = {
    "anime": ("Anime", "anime-cel", "2d-cel",
              "Make it a Japanese TV-anime short: cel-shaded characters with tapered ink outlines, big expressive eyes, comedic reaction faces, painted skies, speed lines and impact frames on emphasis, subtitles in anime style."),
    "roblox": ("Roblox", "paper-cutout", "2d-vector",
               "Make it in a blocky toy-avatar look: characters built from rigid rounded boxes (torso, head, 2 arms, 2 legs) in flat saturated plastic colours with a glossy highlight, a flat baseplate world, floating nameplates and a slow orbiting camera. Original avatars only: no real game characters, logos or UI marks."),
    "minecraft": ("Minecraft", "pixel-art", "2d-pixel",
                  "Make it in a cubic voxel-world look: everything is built from 16x16-texel blocks, drawn at low resolution and upscaled with nearest-neighbour, earth palette, block bevels and ambient occlusion, stepped animation, day/night palette swaps. Original blocks and characters only: no real game assets or marks."),
    "pubg": ("PUBG", "anime-cel", "2d-cel",
             "Make it a gritty tactical battle-royale look: desaturated olive/khaki palette with teal shadows, heavy vignette and film grain, handheld camera shake and recoil kicks, compass strip / minimap / kill-feed HUD overlays, small realistic-proportion silhouettes. Original soldiers, maps and HUD art only: no real game assets or marks."),
    "pixar": ("Pixar", "anime-cel", "2d-cel",
              "Make it a warm 3D-animated-feature look drawn in 2D: soft multi-stop lighting (warm key, cool fill, bounce), rim light, gentle depth-of-field bokeh, rounded appealing character shapes with squash-and-stretch and eased motion. Switch off cel banding and hard outlines in the engine (soft gradients instead). Original characters only: no real studio characters or marks."),
    "paper-cut": ("Paper Cut Art", "paper-cutout", "2d-paper",
                  "Make it handmade paper-cut stop-motion: layered cardstock pieces with deckled cut edges, a soft drop shadow under every layer, fibre texture, warm lamp falloff, jointed puppets with brass pins, everything moving in 12 fps steps."),
}


def _build() -> dict[str, Preset]:
    out = {}
    for pid, (label, engine, medium, prompt) in _BASE.items():
        r = rules_for(pid)
        out[pid] = Preset(pid, label, engine, medium, prompt, r["palette_rules"], r["camera_motion_rules"], r["cpu_render_hints"])
    return out


PRESETS: dict[str, Preset] = _build()


def get(preset_id: str | None) -> Preset | None:
    return PRESETS.get(preset_id or "")


def all_presets() -> list[dict[str, Any]]:
    return [p.public() for p in PRESETS.values()]


def metrics_from_report(report: dict | None) -> list[str]:
    """The measured facts from analyze.py that the preset must respect (pacing, tempo, brightness, camera)."""
    r = report or {}
    out = []
    p, a, ls, v = r.get("pacing") or {}, r.get("audio") or {}, r.get("look_summary") or {}, r.get("video") or {}
    if v.get("duration"):
        out.append(f"reference length {v['duration']:.1f} s at {v.get('fps') or '?'} fps, {v.get('width')}x{v.get('height')}")
    if p.get("count"):
        out.append(f"{p['count']} shots, mean shot {p.get('mean_shot_s')} s (shortest {p.get('shortest_s')} s)")
    bpm = a.get("bpm") or (a.get("fallback") or {}).get("bpm")
    if bpm:
        out.append(f"tempo {bpm} BPM" + (" (assumed grid, no usable audio)" if not a.get("bpm") else ""))
    if ls:
        out.append(f"mean brightness {ls.get('mean_brightness')}, moving-camera shots {ls.get('moving_camera_shots')}, camera moves {', '.join(ls.get('camera_kinds') or []) or 'none'}")
    return out


def prompt_block(preset_id: str | None, report: dict | None = None) -> str:
    """Text added to every agent prompt of a project that has a preset ('' when it has none)."""
    p = get(preset_id)
    if not p:
        return ""
    m = metrics_from_report(report)
    return "\n".join([
        f"STYLE PRESET (chosen by the user, binding): {p.label} [{p.id}]. Engine: {p.engine} (analysis/route.json must say engine \"{p.engine}\", medium \"{p.medium}\"; do not pick another engine).",
        f"Look: {p.instant_prompt}",
        f"Palette: {p.palette_rules}",
        f"Camera and motion: {p.camera_motion_rules}",
        f"CPU render hints: {p.cpu_render_hints}",
        f"When encoding the final film run render.py with --post={p.id} (CPU post-filter), unless the engine already draws this look natively.",
        *([f"Reference measurements to honour (from analysis/report.json): " + "; ".join(m) + ". Keep the reference's pacing and timing, change only the visual style."] if m else []),
    ])


def enforce_route(project_dir: Path, preset_id: str | None) -> bool:
    """Make analysis/route.json agree with the preset (the director may have chosen differently). Returns True if it was changed."""
    p = get(preset_id)
    f = Path(project_dir) / "analysis" / "route.json"
    if not p or not f.exists():
        return False
    try:
        route = json.loads(f.read_text(encoding="utf-8-sig"))
    except ValueError:
        return False
    want = {"engine": p.engine, "medium": p.medium, "style": p.id, "style_preset": p.id}
    if all(route.get(k) == v for k, v in want.items()):
        return False
    route.update(want)
    f.write_text(json.dumps(route, ensure_ascii=False, indent=1), encoding="utf-8")
    return True
