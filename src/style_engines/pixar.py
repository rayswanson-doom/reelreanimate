"""Pixar-style (2D approximation): soft multi-stop lighting, warm key / cool fill, rim and bounce light, bokeh depth of field, eased motion."""
from __future__ import annotations

import cv2
import numpy as np
from PIL import Image

from ._common import blur, ease_in_out_cubic, luma, saturate, smoothstep, to_f, to_img

ID = "pixar"


def multi_stop_light(h: int, w: int, key=(1.0, 0.86, 0.68), fill=(0.55, 0.68, 0.95), bounce=(1.0, 0.72, 0.5)) -> np.ndarray:
    """Three-stop lighting multiplier: warm key from the upper left, cool fill from the right, warm bounce from below."""
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    u, v = x / w, y / h
    k = np.clip(1.0 - np.hypot(u - 0.15, v - 0.0) / 1.2, 0, 1)[..., None] ** 1.5
    f = np.clip(1.0 - np.hypot(u - 1.0, v - 0.3) / 1.1, 0, 1)[..., None] ** 1.5
    b = np.clip((v - 0.65) / 0.35, 0, 1)[..., None] ** 2
    light = 0.78 + 0.32 * k * np.array(key, np.float32) + 0.16 * f * np.array(fill, np.float32) + 0.10 * b * np.array(bounce, np.float32)
    return light


def rim_light(a: np.ndarray, strength: float = 0.5) -> np.ndarray:
    """Bright warm edge on the lit side of every form: gradient of the blurred luminance, only where it faces up-left."""
    g = blur(luma(a), 2.0)
    gx, gy = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)
    facing = np.clip(-(gx + gy) * 6.0, 0, 1)                       # brightness falls off toward the lower right => edge faces upper left
    return (blur(facing, 1.2) * strength)[..., None] * np.array([1.0, 0.9, 0.75], np.float32)


def bokeh_dof(a: np.ndarray, focus_y: float = 0.62, max_sigma: float = 7.0, bokeh: float = 0.5) -> np.ndarray:
    """Depth from image height (higher = farther): blur grows away from the focus row; bright spots in the far field bloom into discs."""
    h, w = a.shape[:2]
    far = np.clip((focus_y - np.arange(h, dtype=np.float32) / h) / focus_y, 0, 1)[:, None, None]
    layers = [a, blur(a, max_sigma / 3), blur(a, max_sigma * 2 / 3), blur(a, max_sigma)]
    t = far * (len(layers) - 1)
    i = np.clip(np.floor(t).astype(int), 0, len(layers) - 2)
    out = np.zeros_like(a)
    for k in range(len(layers) - 1):
        wgt = np.where(i == k, 1 - (t - k), 0) + np.where(i == k - 1, t - (k - 1), 0)
        out += layers[k] * wgt
    out += layers[-1] * np.where(i == len(layers) - 2, t - (len(layers) - 2), 0)
    if bokeh > 0:
        hi = np.clip(luma(a) - 0.82, 0, 1) * far[..., 0]
        disc = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15)).astype(np.float32)
        disc /= disc.sum()
        out += cv2.filter2D(hi, -1, disc)[..., None] * 14.0 * bokeh
    return out


def ease(x: float) -> float:
    """Ease-in/out for rig motion (anticipation and settle read as 'weight')."""
    return ease_in_out_cubic(x)


def apply(img: Image.Image, t: float = 0.0, intensity: float = 1.0, **_) -> Image.Image:
    a = to_f(img)
    h, w = a.shape[:2]
    a = saturate(a, 1.12)
    a = a * (1 + (multi_stop_light(h, w) - 1) * intensity)
    a = a + rim_light(a, 0.45 * intensity)
    a = bokeh_dof(a, max_sigma=6.0 * intensity, bokeh=0.4 * intensity)
    return to_img(np.clip(a, 0, 1) ** 0.96)


RULES = {
    "palette_rules": "Warm key (peach-gold) vs cool fill (periwinkle) with saturated mid-tones; shadows tinted blue-violet, never grey; skin and fur get a subsurface warm glow; backgrounds slightly desaturated so characters pop.",
    "camera_motion_rules": "Slow eased dolly or crane (ease-in/out, never linear), rack focus between foreground and subject, 2-3 s holds on expressive faces, squash-and-stretch on bounces with 2-frame anticipation.",
    "cpu_render_hints": "Build the soft light as one gradient multiplier and cache it; DOF uses 4 pre-blurred layers (~60 ms per 1080p frame); run the post at 1280x720 when the machine is slow.",
}
