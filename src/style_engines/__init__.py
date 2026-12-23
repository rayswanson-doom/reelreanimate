"""CPU-only visual treatments for the six instant style presets. Each module has apply(PIL.Image, t, intensity, **opts) -> PIL.Image
and RULES (palette_rules, camera_motion_rules, cpu_render_hints) that feed the agents' prompts."""
from __future__ import annotations

from importlib import import_module
from typing import Any

from PIL import Image

MODULES = {"anime": "anime", "roblox": "roblox", "minecraft": "minecraft", "pubg": "pubg", "pixar": "pixar", "paper-cut": "paper_cut"}


def module_for(preset_id: str):
    if preset_id not in MODULES:
        raise KeyError(f"unknown style preset: {preset_id}")
    return import_module(f"{__name__}.{MODULES[preset_id]}")


def rules_for(preset_id: str) -> dict[str, str]:
    return dict(module_for(preset_id).RULES)


def apply_frame(preset_id: str, img: Image.Image, t: float = 0.0, intensity: float = 1.0, **opts: Any) -> Image.Image:
    return module_for(preset_id).apply(img, t, intensity, **opts)
