"""Anime: cel-quantised shading, ink outlines, speed lines and impact flashes (extends the anime-cel skill's look to any frame)."""
from __future__ import annotations

import math

import cv2
import numpy as np
from PIL import Image

from ._common import blur, frame_seed, luma, saturate, to_f, to_img

ID = "anime"


def cel_shade(a: np.ndarray, levels: int = 4, smooth: float = 1.2) -> np.ndarray:
    """Flatten colour into `levels` luminance bands per pixel (hue kept), after a bilateral smooth so bands stay clean."""
    a8 = (np.clip(a, 0, 1) * 255).astype(np.uint8)
    sm = cv2.bilateralFilter(a8, d=7, sigmaColor=40, sigmaSpace=5).astype(np.float32) / 255.0
    y = luma(sm)[..., None]
    q = np.floor(y * levels + 0.5) / levels
    return np.clip(sm * (q / np.maximum(y, 1e-3)), 0, 1)


def ink_lines(a: np.ndarray, thickness: int = 2) -> np.ndarray:
    """(h, w, 1) mask, 1 where a dark outline goes: Canny on the smoothed luminance, thickened."""
    g = (luma(a) * 255).astype(np.uint8)
    e = cv2.Canny(cv2.GaussianBlur(g, (0, 0), 1.1), 60, 140)
    if thickness > 1:
        e = cv2.dilate(e, np.ones((thickness, thickness), np.uint8))
    return (cv2.GaussianBlur(e, (0, 0), 0.6).astype(np.float32) / 255.0)[..., None]


def speed_lines(h: int, w: int, t: float, n: int = 90, inner: float = 0.28, seed: int = 7) -> np.ndarray:
    """(h, w, 1) radial speed lines converging on the centre; the pattern flickers at 12 fps like hand-drawn ones."""
    rng = np.random.default_rng(seed + frame_seed(t, 12))
    m = np.zeros((h, w), np.uint8)
    cx, cy, rmax = w / 2, h / 2, math.hypot(w, h) / 2
    for _ in range(n):
        ang = rng.uniform(0, 2 * math.pi)
        r0, r1 = rmax * rng.uniform(inner, inner + 0.25), rmax * 1.05
        wd = rng.uniform(0.004, 0.018)
        pts = np.array([[cx + r0 * math.cos(ang), cy + r0 * math.sin(ang)],
                        [cx + r1 * math.cos(ang - wd), cy + r1 * math.sin(ang - wd)],
                        [cx + r1 * math.cos(ang + wd), cy + r1 * math.sin(ang + wd)]], np.int32)
        cv2.fillConvexPoly(m, pts, 255)
    return (m.astype(np.float32) / 255.0)[..., None]


def impact_flash(strength: float) -> float:
    """0..1 brightness boost for an impact frame (call with 1.0 on the hit frame, decaying over ~3 frames)."""
    return max(0.0, min(1.0, strength))


def apply(img: Image.Image, t: float = 0.0, intensity: float = 1.0, *, speed: float = 0.0, impact: float = 0.0, **_) -> Image.Image:
    a = to_f(img)
    out = cel_shade(a, levels=4 if intensity >= 0.5 else 6)
    out = saturate(out, 1.0 + 0.25 * intensity)
    out = out * (1 - ink_lines(a) * 0.85 * intensity)                  # dark ink
    if speed > 0:
        sl = speed_lines(*a.shape[:2], t)
        out = out * (1 - sl * speed * 0.35) + sl * speed * 0.65        # light lines over the picture
    if impact > 0:
        out = out + (1 - out) * impact_flash(impact) * 0.7
    return to_img(out)


RULES = {
    "palette_rules": "Flat cel colours with 2-3 tone bands per surface (base, shadow, highlight); saturated sky and skin tones; one dark ink colour for all outlines (never pure black on light hair).",
    "camera_motion_rules": "Mostly locked-off shots with slow push-ins; dramatic zoom + speed lines for emphasis; hold on a drawing and animate on 2s or 3s (8-12 drawings per second); impact frame = 2 frames of high-contrast flash.",
    "cpu_render_hints": "Quantise at encode time with the post filter (bilateral + Canny, ~40 ms per 1080p frame); render the engine at 1280x720 and keep outlines in the engine, not the filter, when the cast is vector-drawn.",
}
