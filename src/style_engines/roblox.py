"""Roblox-style: blocky 2.5D figures with glossy plastic highlights, saturated flat colours, UI nameplates and an orbiting camera."""
from __future__ import annotations

import math

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from ._common import blur, luma, saturate, to_f, to_img

ID = "roblox"


def plastic(a: np.ndarray, gloss: float = 0.5) -> np.ndarray:
    """Soft top-left specular sheen + slightly lifted, saturated colour: the 'injection-moulded plastic' read."""
    h, w = a.shape[:2]
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    sheen = np.exp(-(((x - w * 0.30) / (w * 0.55)) ** 2 + ((y - h * 0.18) / (h * 0.45)) ** 2))[..., None]
    edge = blur(np.abs(cv2.Laplacian(luma(a), cv2.CV_32F, ksize=3)), 1.5)[..., None]   # bevel catches light on edges
    out = saturate(a, 1.3)
    out = out + (1 - out) * (sheen * 0.18 * gloss) + np.clip(edge * 4.0, 0, 0.25) * 0.5 * gloss
    return np.clip(out * 1.04, 0, 1)


def flat_tone(a: np.ndarray, levels: int = 6) -> np.ndarray:
    """Posterise per channel so surfaces read as moulded flat colour with no photo noise."""
    return np.floor(a * levels + 0.5) / levels


def nameplate(img: Image.Image, xy: tuple[int, int], text: str, scale: float = 1.0) -> Image.Image:
    """The floating name tag above a character: rounded translucent bar, white text, thin shadow."""
    img = img.convert("RGB").copy()
    d = ImageDraw.Draw(img, "RGBA")
    try:
        f = ImageFont.truetype("arial.ttf", int(26 * scale))
    except OSError:
        f = ImageFont.load_default()
    box = d.textbbox((0, 0), text, font=f)
    tw, th = box[2] - box[0], box[3] - box[1]
    x, y = xy
    pad = int(10 * scale)
    d.rounded_rectangle((x - tw // 2 - pad, y - pad, x + tw // 2 + pad, y + th + pad), radius=int(8 * scale), fill=(20, 20, 20, 150))
    d.text((x - tw // 2 + 1, y + 1), text, font=f, fill=(0, 0, 0, 160))
    d.text((x - tw // 2, y), text, font=f, fill=(255, 255, 255, 255))
    return img


def orbit(t: float, period: float = 8.0, radius: float = 1.0, tilt: float = 0.12) -> dict:
    """Camera orbit around the subject: yaw (radians), x/y offset (fraction of frame) and zoom, for the engine's camera."""
    ang = 2 * math.pi * (t % period) / period
    return {"yaw": ang, "x": math.sin(ang) * 0.06 * radius, "y": math.cos(ang * 0.5) * tilt * 0.2, "zoom": 1.0 + 0.04 * (1 - math.cos(ang)) * radius}


def apply(img: Image.Image, t: float = 0.0, intensity: float = 1.0, **_) -> Image.Image:
    a = to_f(img)
    return to_img(plastic(flat_tone(a, 14), 0.4 + 0.6 * intensity))


RULES = {
    "palette_rules": "Primary-toy palette: saturated red, blue, yellow, green plus light grey baseplate; no gradients except a soft plastic sheen; every limb and torso is a rounded box in one colour.",
    "camera_motion_rules": "Third-person orbit around the hero (slow 8 s yaw), shallow top-down tilt, jump-cut to over-the-shoulder for dialogue; characters move on a 12-15 fps stepped walk with rigid limb swings; nameplate floats above each speaker.",
    "cpu_render_hints": "Build characters from rigid boxes (the paper-cutout joint rig without paper texture); add the plastic sheen in post (blur + gradient, ~25 ms per 1080p frame); keep the baseplate flat-coloured.",
}
