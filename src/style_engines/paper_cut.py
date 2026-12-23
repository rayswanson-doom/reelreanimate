"""Paper Cut Art: layered cardstock with drop shadows, deckle/cut edges, paper grain and 12 fps stop-motion stepping
(builds on the paper-cutout engine: its jointed puppets stay the rig, this adds layer and edge treatment)."""
from __future__ import annotations

import cv2
import numpy as np
from PIL import Image

from ._common import blur, grain, to_f, to_img, vignette

ID = "paper-cut"


def step_time(t: float, fps: float = 12.0) -> float:
    """Hold every pose for 1/fps seconds: the stop-motion stutter (feed this to the engine instead of t)."""
    return int(t * fps + 1e-6) / fps


def jitter(t: float, seed: int, amp_px: float = 1.6, fps: float = 12.0) -> tuple[float, float, float]:
    """Per-step hand-placement wobble for a layer: (dx, dy, rotation degrees), stable within one step."""
    rng = np.random.default_rng(seed * 100003 + int(t * fps + 1e-6))
    return float(rng.uniform(-amp_px, amp_px)), float(rng.uniform(-amp_px, amp_px)), float(rng.uniform(-0.4, 0.4))


def deckle(alpha: np.ndarray, roughness: float = 2.2, seed: int = 5) -> np.ndarray:
    """Torn/cut edge: displace the alpha edge with smooth noise, then re-threshold with a soft fibre rim."""
    h, w = alpha.shape
    rng = np.random.default_rng(seed)
    n = cv2.GaussianBlur(rng.normal(0, 1, (h, w)).astype(np.float32), (0, 0), 1.6)
    n /= max(1e-6, float(np.abs(n).max()))
    soft = cv2.GaussianBlur(alpha, (0, 0), 1.4) + n * 0.28 * roughness / 2.2
    return np.clip((soft - 0.5) * 6.0 + 0.5, 0, 1)


def paper_layer(rgba: Image.Image, depth: int = 1, seed: int = 5, shadow_alpha: float = 0.45) -> Image.Image:
    """One cardstock layer: deckle the cut, add a thin lighter fibre rim, and cast a soft shadow whose offset grows with depth."""
    a = np.asarray(rgba.convert("RGBA"), dtype=np.float32) / 255.0
    alpha = deckle(a[..., 3], seed=seed)
    rgb = a[..., :3]
    rim = np.clip(alpha - cv2.erode(alpha, np.ones((3, 3), np.uint8)), 0, 1)[..., None]
    rgb = np.clip(rgb + rim * 0.12, 0, 1)
    h, w = alpha.shape
    off = 3 + 3 * depth
    sh = np.zeros((h, w), np.float32)
    sh[off:, off:] = alpha[: h - off, : w - off]
    sh = cv2.GaussianBlur(sh, (0, 0), 2 + depth * 1.5) * shadow_alpha
    out_a = alpha + sh * (1 - alpha)
    out_rgb = (rgb * alpha[..., None]) / np.maximum(out_a[..., None], 1e-4)
    return Image.fromarray((np.dstack([np.clip(out_rgb, 0, 1), out_a]) * 255 + 0.5).astype(np.uint8), "RGBA")


def paper_grain(h: int, w: int, seed: int = 11, amount: float = 0.04) -> np.ndarray:
    """Cardstock fibre: fine noise plus slow blotches, multiplied onto the picture."""
    fine = np.random.default_rng(seed).normal(0, amount, (h, w, 1)).astype(np.float32)
    blot = blur(np.random.default_rng(seed + 1).normal(0, 1, (h, w, 1)).astype(np.float32), 18)[..., None] if False else cv2.GaussianBlur(
        np.random.default_rng(seed + 1).normal(0, 1, (h, w)).astype(np.float32), (0, 0), 18)[..., None] * amount * 6
    return fine + blot


def apply(img: Image.Image, t: float = 0.0, intensity: float = 1.0, **_) -> Image.Image:
    a = to_f(img)
    h, w = a.shape[:2]
    a = a * (1 + paper_grain(h, w) * intensity)                           # fibre (fixed: the paper does not move)
    lamp = np.array([1.04, 1.0, 0.92], np.float32)                        # warm desk lamp
    a = a * lamp * vignette(h, w, 0.22 * intensity, 1.8)
    a = a + grain(h, w, int(t * 12 + 1e-6), 0.008 * intensity)           # lamp flicker per held step
    return to_img(a)


RULES = {
    "palette_rules": "Construction-paper colours (mustard, tomato red, teal, cream, kraft brown), flat per piece with faint fibre texture; every layer casts a soft shadow, deeper layers cast longer ones; warm lamp falloff at the corners.",
    "camera_motion_rules": "Locked top-down camera with small stepped slides; characters move in 12 fps steps with 1-2 px hand-placement wobble; scene changes by sliding or flipping a card, never dissolving.",
    "cpu_render_hints": "Render pieces to RGBA once and cache; deckle + shadow per layer ~10 ms; paper grain is static so compute it once per resolution.",
}
