---
name: minecraft
engine: pixel-art
medium: 2d-pixel
priority: 55
preset: true
---
# Minecraft (instant style preset)

Chosen with one click in the studio (or `style_preset=minecraft` when creating a project); it overrides the router. The look is an **original 2D approximation** of the genre's visual language: no logos, characters, maps or assets from any game or studio.

## Recognition features
- Visuals: 16x16 texel blocks, nearest-neighbour pixels, earth palette, block bevels, day/night swaps
- Editing: Block-world camera with head-bob; stepped 4-8 fps animation
- Text: Plain pixel-font captions

## Production defaults
- Engine: `pixel-art` (see its SKILL.md for the API). 1920x1080 (or 1280x720 on slow CPUs), 24 fps.
- Instant prompt: Make it in a cubic voxel-world look: everything is built from 16x16-texel blocks, drawn at low resolution and upscaled with nearest-neighbour, earth palette, block bevels and ambient occlusion, stepped animation, day/night palette swaps. Original blocks and characters only: no real game assets or marks.
- Palette: Earth palette: grass green, dirt brown, stone grey, wood tan, sky blue; 16-32 colours total; each surface a 16x16 texture with 2-3 close shades of noise; no smooth gradients (sky may band).
- Camera and motion: First/third-person block-world camera with a gentle head-bob; stepped 4-8 fps walk cycles; day-night sun arc as a palette swap; break/place animations as 3-frame crack overlays.
- CPU: Draw at 480x270 and scale 4x with nearest-neighbour (the pixel-art engine does this); apply pixelate+palette+AO in post only for footage that was not made at low resolution.
- Encode with `python render.py --encode --post=minecraft` to apply the CPU post-filter (`src/style_engines/`).

## Known pitfalls
- The post-filter works on finished frames: it cannot add geometry (3D depth, real voxels). Build the right silhouettes in the engine first.
- Keep the reference's pacing and beat grid from `analysis/report.json`; a preset changes the look, not the timing.
- (Add pitfalls learned in later productions here.)
