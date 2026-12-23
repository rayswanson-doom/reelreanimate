---
name: anime
engine: anime-cel
medium: 2d-cel
priority: 55
preset: true
---
# Anime (instant style preset)

Chosen with one click in the studio (or `style_preset=anime` when creating a project); it overrides the router. The look is an **original 2D approximation** of the genre's visual language: no logos, characters, maps or assets from any game or studio.

## Recognition features
- Visuals: Cel-shaded, tapered ink outlines, big eyes, comedic reactions, painted skies, speed lines, impact frames
- Editing: Fast cuts on beat in action, long holds in dialogue; dramatic zooms
- Text: Anime-style subtitles (large, outlined)

## Production defaults
- Engine: `anime-cel` (see its SKILL.md for the API). 1920x1080 (or 1280x720 on slow CPUs), 24 fps.
- Instant prompt: Make it a Japanese TV-anime short: cel-shaded characters with tapered ink outlines, big expressive eyes, comedic reaction faces, painted skies, speed lines and impact frames on emphasis, subtitles in anime style.
- Palette: Flat cel colours with 2-3 tone bands per surface (base, shadow, highlight); saturated sky and skin tones; one dark ink colour for all outlines (never pure black on light hair).
- Camera and motion: Mostly locked-off shots with slow push-ins; dramatic zoom + speed lines for emphasis; hold on a drawing and animate on 2s or 3s (8-12 drawings per second); impact frame = 2 frames of high-contrast flash.
- CPU: Quantise at encode time with the post filter (bilateral + Canny, ~40 ms per 1080p frame); render the engine at 1280x720 and keep outlines in the engine, not the filter, when the cast is vector-drawn.
- Encode with `python render.py --encode --post=anime` to apply the CPU post-filter (`src/style_engines/`).

## Known pitfalls
- The post-filter works on finished frames: it cannot add geometry (3D depth, real voxels). Build the right silhouettes in the engine first.
- Keep the reference's pacing and beat grid from `analysis/report.json`; a preset changes the look, not the timing.
- (Add pitfalls learned in later productions here.)
