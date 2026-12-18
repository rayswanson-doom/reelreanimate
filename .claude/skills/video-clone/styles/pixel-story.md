---
name: pixel-story
engine: pixel-art
medium: 2d-pixel
priority: 70
---
# Pixel-art short story (retro-game feel)

## Recognition features
- Visuals: visible square pixels, a limited palette, dithered gradients, 1-pixel outlines; characters look like game sprites
- Motion: character motion is frame by frame (8–12 fps), while camera pans are smooth; game UI elements are common (dialogue boxes, health bars, !)
- Editing: a fast pace, often pixel dissolves and diamond / block transitions
- Sound: 8-bit / chiptune or lo-fi music is common

## Production defaults
- 1920×1080, 24 fps; the engine draws at low resolution internally and upscales with nearest-neighbour; the camera and positions are both snapped to pixels
- Characters are always original; start from the engine's cast.js and adjust the look
- Captions use the engine's pixel-style captions (drawn at full resolution so they stay legible on a phone)
- For all API and drawing rules, `.claude/skills/pixel-art/SKILL.md` and `GUIDE.md` are authoritative

## Known pitfalls
- Characters are tiny at 1× (40–65 pixels tall); for expression shots enlarge with `punch(2)`; avoid mixing different pixel sizes within one section
- The arms only reach head height at most; raising a hand in side view blocks the face → use the front view for reaching up to something high
- A turn is a direct switch of view (no in-between frame); hide it with a fast action or a camera cut
- Captions use `say()` (3× size by default, legible on a phone); at most about 20 Chinese characters per line; split into two sentences if longer
- DotGothic16 lacks some Traditional Chinese characters (e.g. 你), which automatically fall back to Noto Sans TC, with slightly different glyph shapes
- Blocks / dither transitions: once the previous shot is fully covered, the next shot must start revealing immediately; there must not be ≥ 3 frames of nearly all-black between them (4 black frames were seen in testing, and it looked like a blink)
- Do not lay a uniform 1-pixel dot grid over the whole frame at once for a dither dissolve (it looks like a screen door) → use a narrow ring of dither spreading outward from the centre, and keep the dissolve technique consistent across one video
- Dialogue: after the typing finishes, hold at least 1.2 seconds before closing the box (this was the only must-fix in the final critique's first round)
- At 12 fps, big pose changes (sitting down, curling up, turning around) need an extra in-between pose; a tail or ears must not teleport to the other side in a single frame
- In far-away snowfield / grassland shots the character is only a dozen or so pixels, so emotion can only be conveyed through motion and emotes (! ?); cut to a medium shot or `punch(2)` for sections where the expression must be seen
- Do not use a regular grid pattern for effects such as smoke, fog and sparks; zoomed in it looks like a symbol (#); use irregular dithered clumps
- (Add each new pitfall learned in later productions here)
