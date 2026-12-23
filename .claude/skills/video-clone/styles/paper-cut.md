---
name: paper-cut
engine: paper-cutout
medium: 2d-paper
priority: 55
preset: true
---
# Paper Cut Art (instant style preset)

Chosen with one click in the studio (or `style_preset=paper-cut` when creating a project); it overrides the router. The look is an **original 2D approximation** of the genre's visual language: no logos, characters, maps or assets from any game or studio.

## Recognition features
- Visuals: Layered cardstock, deckled cut edges, soft layer shadows, paper fibre, warm lamp falloff, brass-pin puppets
- Editing: Locked top-down camera, 12 fps stepped moves, slide/flip transitions
- Text: Cut-paper letters or paper labels

## Production defaults
- Engine: `paper-cutout` (see its SKILL.md for the API). 1920x1080 (or 1280x720 on slow CPUs), 24 fps.
- Instant prompt: Make it handmade paper-cut stop-motion: layered cardstock pieces with deckled cut edges, a soft drop shadow under every layer, fibre texture, warm lamp falloff, jointed puppets with brass pins, everything moving in 12 fps steps.
- Palette: Construction-paper colours (mustard, tomato red, teal, cream, kraft brown), flat per piece with faint fibre texture; every layer casts a soft shadow, deeper layers cast longer ones; warm lamp falloff at the corners.
- Camera and motion: Locked top-down camera with small stepped slides; characters move in 12 fps steps with 1-2 px hand-placement wobble; scene changes by sliding or flipping a card, never dissolving.
- CPU: Render pieces to RGBA once and cache; deckle + shadow per layer ~10 ms; paper grain is static so compute it once per resolution.
- Encode with `python render.py --encode --post=paper-cut` to apply the CPU post-filter (`src/style_engines/`).

## Known pitfalls
- The post-filter works on finished frames: it cannot add geometry (3D depth, real voxels). Build the right silhouettes in the engine first.
- Keep the reference's pacing and beat grid from `analysis/report.json`; a preset changes the look, not the timing.
- (Add pitfalls learned in later productions here.)
