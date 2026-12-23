"""Minecraft-style: a 16x16-texel block grid, nearest-neighbour upscaling, a limited palette, bevelled block edges and ambient occlusion."""
from __future__ import annotations

import cv2
import numpy as np
from PIL import Image

from ._common import luma, to_f, to_img

ID = "minecraft"


def pixelate(a: np.ndarray, block: int) -> np.ndarray:
    h, w = a.shape[:2]
    small = cv2.resize(a, (max(1, w // block), max(1, h // block)), interpolation=cv2.INTER_AREA)
    return cv2.resize(small, (w, h), interpolation=cv2.INTER_NEAREST)


def quantize_palette(a: np.ndarray, colors: int = 24) -> np.ndarray:
    """Median-cut-free palette limit: k-means on a sample, then nearest colour (deterministic seed)."""
    flat = a.reshape(-1, 3)
    idx = np.random.default_rng(1).choice(len(flat), size=min(len(flat), 4000), replace=False)
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 12, 0.5)
    cv2.setRNGSeed(1)
    _, _, cen = cv2.kmeans(flat[idx].astype(np.float32), min(colors, len(idx)), None, crit, 1, cv2.KMEANS_PP_CENTERS)
    d = ((flat[:, None, :] - cen[None, :, :]) ** 2).sum(-1)
    return cen[d.argmin(1)].reshape(a.shape)


def block_bevel(a: np.ndarray, block: int, ao: float = 0.35) -> np.ndarray:
    """Per-block ambient occlusion: bright top/left rim, dark bottom/right rim and a darker block when its neighbour above is brighter."""
    h, w = a.shape[:2]
    y, x = np.mgrid[0:h, 0:w]
    u, v = (x % block) / block, (y % block) / block
    shade = np.ones((h, w), np.float32)
    shade += np.where(u < 1 / 8, 0.12, 0) + np.where(v < 1 / 8, 0.12, 0)
    shade -= np.where(u > 7 / 8, 0.18, 0) + np.where(v > 7 / 8, 0.22, 0)
    gh, gw = h // block, w // block
    if gh > 1 and gw > 1:
        cell = cv2.resize(luma(a), (gw, gh), interpolation=cv2.INTER_AREA)
        up = np.vstack([cell[:1], cell[:-1]])
        occl = np.clip(up - cell, 0, 1) * 1.2 * ao                                 # darker where the block above is brighter (overhang)
        shade -= cv2.resize(occl, (w, h), interpolation=cv2.INTER_NEAREST)
    return np.clip(a * shade[..., None], 0, 1)


def apply(img: Image.Image, t: float = 0.0, intensity: float = 1.0, *, block: int | None = None, colors: int = 24, **_) -> Image.Image:
    a = to_f(img)
    b = block or max(4, round(a.shape[1] / 160))                                    # ~160 blocks across: chunky but readable
    p = quantize_palette(pixelate(a, b), colors)
    return to_img(block_bevel(p, b, ao=0.35 * intensity))


RULES = {
    "palette_rules": "Earth palette: grass green, dirt brown, stone grey, wood tan, sky blue; 16-32 colours total; each surface a 16x16 texture with 2-3 close shades of noise; no smooth gradients (sky may band).",
    "camera_motion_rules": "First/third-person block-world camera with a gentle head-bob; stepped 4-8 fps walk cycles; day-night sun arc as a palette swap; break/place animations as 3-frame crack overlays.",
    "cpu_render_hints": "Draw at 480x270 and scale 4x with nearest-neighbour (the pixel-art engine does this); apply pixelate+palette+AO in post only for footage that was not made at low resolution.",
}
