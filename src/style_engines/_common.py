"""Shared helpers for the style engines: CPU-only numpy + OpenCV + Pillow (no GPU, no Node)."""
from __future__ import annotations

import math

import cv2
import numpy as np
from PIL import Image


def to_f(img: Image.Image) -> np.ndarray:
    return np.asarray(img.convert("RGB"), dtype=np.float32) / 255.0


def to_img(a: np.ndarray) -> Image.Image:
    return Image.fromarray((np.clip(a, 0, 1) * 255.0 + 0.5).astype(np.uint8), "RGB")


def luma(a: np.ndarray) -> np.ndarray:
    return a[..., 0] * 0.2126 + a[..., 1] * 0.7152 + a[..., 2] * 0.0722


def saturate(a: np.ndarray, k: float) -> np.ndarray:
    g = luma(a)[..., None]
    return g + (a - g) * k


def blur(a: np.ndarray, sigma: float) -> np.ndarray:
    return cv2.GaussianBlur(a, (0, 0), max(0.1, sigma))


def vignette(h: int, w: int, strength: float, power: float = 2.2) -> np.ndarray:
    """(h, w, 1) multiplier: 1 in the middle, 1 - strength in the corners."""
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    r = np.sqrt(((x - w / 2) / (w / 2)) ** 2 + ((y - h / 2) / (h / 2)) ** 2) / math.sqrt(2)
    return (1.0 - strength * np.clip(r, 0, 1) ** power)[..., None]


def grain(h: int, w: int, seed: int, amount: float) -> np.ndarray:
    """Zero-mean film grain, different every frame (seed = frame index) but reproducible."""
    return np.random.default_rng(seed).normal(0.0, amount, (h, w, 1)).astype(np.float32)


def smoothstep(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def ease_in_out_cubic(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def frame_seed(t: float, fps: float = 24.0) -> int:
    return int(round(t * fps))
