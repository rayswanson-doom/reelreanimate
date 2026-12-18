---
name: anime-cel
engine: anime-cel
medium: 2d-cel
priority: 75
---
# Japanese TV-anime cel-shaded style (anime-feel characters and staging)

## Recognition features
- Visuals: clean line art with varying thickness, flat colour fills + a single hard shadow tone + highlights, big eyes, hair in clumps, beautiful gradient skies and clouds
- Staging: speed lines, concentration lines, impact frames, flashes, exaggerated expressions (sweat drop, anger vein, sparkle eyes, dot eyes), animation on twos / threes
- Editing: the shot language of TV anime (expression close-ups, reaction shots, held frames + camera pans)
- Common subjects: school, slice-of-life comedy, youth, MVs

## Production defaults
- 1920×1080, 24 fps; character motion onTwos, camera pans may be smooth
- Characters are always original (never imitate existing anime characters); start from the engine's cast.js and adjust the look
- Captions use the anime subtitle style (white text with a dark outline), and must stay legible on a phone
- For all API and drawing rules, `.claude/skills/anime-cel/SKILL.md` and `GUIDE.md` are authoritative

## Known pitfalls
- The side view is the weakest (the back of the head looks like a plateau); for important acting use the front or a 3/4 view
- There are no ready-made poses for back view, looking down / up, or sitting; when needed, avoid them with camera and composition
- The hands are simplified, so keep hand close-up shots to a minimum
- Use onTwos for motion; use `faceAt()` for expression changes (blink + small bounce), do not switch instantly
- (Add each new pitfall learned in later productions here)
