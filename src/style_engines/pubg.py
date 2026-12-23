"""PUBG-style tactical look: desaturated teal/orange grade, film grain, vignette, handheld shake and a HUD compass strip."""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from ._common import frame_seed, grain, luma, saturate, to_f, to_img, vignette

ID = "pubg"


def grade(a: np.ndarray, desat: float = 0.62) -> np.ndarray:
    """Pull saturation down, crush blacks a little, push shadows teal and highlights warm."""
    a = saturate(a, desat)
    y = luma(a)[..., None]
    a = a + (np.array([0.0, 0.03, 0.05], np.float32) * (1 - y)) + (np.array([0.05, 0.02, -0.03], np.float32) * y)
    a = np.clip((a - 0.04) / 0.92, 0, 1)
    return a ** 1.08                                                                 # slightly heavier midtones


def shake(t: float, amp_px: float = 6.0, seed: int = 3) -> tuple[float, float, float]:
    """Handheld offset (dx, dy, roll degrees): sum of three incommensurate sines, deterministic in t."""
    p = seed * 1.7
    dx = amp_px * (0.6 * math.sin(2 * math.pi * 1.3 * t + p) + 0.4 * math.sin(2 * math.pi * 3.1 * t + 2 * p))
    dy = amp_px * (0.6 * math.sin(2 * math.pi * 1.7 * t + 3 * p) + 0.4 * math.sin(2 * math.pi * 2.9 * t + p))
    return dx, dy, 0.25 * math.sin(2 * math.pi * 0.8 * t + p)


def recoil(t: float, t_shot: float, kick_px: float = 22.0, decay: float = 7.0) -> float:
    """Vertical camera kick after a shot at t_shot: instant up, exponential settle."""
    return -kick_px * math.exp(-decay * (t - t_shot)) if t >= t_shot else 0.0


def compass(img: Image.Image, heading_deg: float) -> Image.Image:
    """Top-centre compass strip: ticks every 15 degrees, labels every 45, a white pointer."""
    img = img.convert("RGB").copy()
    d = ImageDraw.Draw(img, "RGBA")
    w, h = img.size
    bw, y0 = int(w * 0.34), int(h * 0.035)
    x0 = (w - bw) // 2
    d.rectangle((x0, y0, x0 + bw, y0 + int(h * 0.034)), fill=(0, 0, 0, 90))
    try:
        f = ImageFont.truetype("arial.ttf", max(12, h // 54))
    except OSError:
        f = ImageFont.load_default()
    names = {0: "N", 45: "NE", 90: "E", 135: "SE", 180: "S", 225: "SW", 270: "W", 315: "NW"}
    for deg in range(-90, 91, 15):
        hd = (round(heading_deg / 15) * 15 + deg) % 360
        x = x0 + bw / 2 + (hd - heading_deg + (180 if abs(hd - heading_deg) > 180 else 0) * (-1 if hd > heading_deg else 1)) / 90 * bw / 2
        if x0 < x < x0 + bw:
            d.line((x, y0 + 2, x, y0 + int(h * 0.012)), fill=(255, 255, 255, 200), width=2)
            if hd in names:
                d.text((x - 8, y0 + int(h * 0.013)), names[hd], font=f, fill=(255, 255, 255, 230))
    d.polygon([(w / 2 - 6, y0 - 8), (w / 2 + 6, y0 - 8), (w / 2, y0 + 2)], fill=(255, 255, 255, 255))
    return img


def apply(img: Image.Image, t: float = 0.0, intensity: float = 1.0, *, heading: float | None = None, grain_amount: float = 0.035, fps: float = 24.0, **_) -> Image.Image:
    a = grade(to_f(img), 1.0 - 0.38 * intensity)
    h, w = a.shape[:2]
    a = a * vignette(h, w, 0.45 * intensity) + grain(h, w, frame_seed(t, fps), grain_amount * intensity)
    out = to_img(a)
    return compass(out, heading) if heading is not None else out


RULES = {
    "palette_rules": "Desaturated olive, khaki, concrete grey and washed sky; teal shadows, warm highlights; muzzle flashes and tracers are the only saturated colour; heavy vignette and 35 mm grain.",
    "camera_motion_rules": "Handheld shake (1-3 Hz, 4-8 px), recoil kick on each shot, slow dolly toward cover, whip-pans between squads; top compass strip, minimap corner and kill-feed lines as HUD overlays.",
    "cpu_render_hints": "Grade + grain + vignette cost ~30 ms per 1080p frame in numpy; seed the grain per frame; draw HUD once as a cached RGBA layer and alpha-composite.",
}
