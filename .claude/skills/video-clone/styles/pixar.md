---
name: pixar
engine: anime-cel
medium: 2d-cel
priority: 55
preset: true
---
# Pixar (instant style preset)

Chosen with one click in the studio (or `style_preset=pixar` when creating a project); it overrides the router. The look is an **original 2D approximation** of the genre's visual language: no logos, characters, maps or assets from any game or studio.

## Recognition features
- Visuals: Warm key/cool fill lighting, rim light, bokeh depth of field, rounded appealing characters, squash and stretch
- Editing: Eased dolly/crane, rack focus, long expressive holds
- Text: Clean soft-edged titles

## Production defaults
- Engine: `anime-cel` (see its SKILL.md for the API). 1920x1080 (or 1280x720 on slow CPUs), 24 fps.
- Instant prompt: Make it a warm 3D-animated-feature look drawn in 2D: soft multi-stop lighting (warm key, cool fill, bounce), rim light, gentle depth-of-field bokeh, rounded appealing character shapes with squash-and-stretch and eased motion. Switch off cel banding and hard outlines in the engine (soft gradients instead). Original characters only: no real studio characters or marks.
- Palette: Warm key (peach-gold) vs cool fill (periwinkle) with saturated mid-tones; shadows tinted blue-violet, never grey; skin and fur get a subsurface warm glow; backgrounds slightly desaturated so characters pop.
- Camera and motion: Slow eased dolly or crane (ease-in/out, never linear), rack focus between foreground and subject, 2-3 s holds on expressive faces, squash-and-stretch on bounces with 2-frame anticipation.
- CPU: Build the soft light as one gradient multiplier and cache it; DOF uses 4 pre-blurred layers (~60 ms per 1080p frame); run the post at 1280x720 when the machine is slow.
- Encode with `python render.py --encode --post=pixar` to apply the CPU post-filter (`src/style_engines/`).

## Known pitfalls
- The post-filter works on finished frames: it cannot add geometry (3D depth, real voxels). Build the right silhouettes in the engine first.
- Keep the reference's pacing and beat grid from `analysis/report.json`; a preset changes the look, not the timing.
- (Add pitfalls learned in later productions here.)
