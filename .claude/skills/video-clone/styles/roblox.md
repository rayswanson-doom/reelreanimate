---
name: roblox
engine: paper-cutout
medium: 2d-vector
priority: 55
preset: true
---
# Roblox (instant style preset)

Chosen with one click in the studio (or `style_preset=roblox` when creating a project); it overrides the router. The look is an **original 2D approximation** of the genre's visual language: no logos, characters, maps or assets from any game or studio.

## Recognition features
- Visuals: Blocky box-built avatars, flat saturated plastic colours with a sheen, baseplate worlds, floating nameplates
- Editing: Orbit camera, jump cuts to over-the-shoulder; stepped limb swings
- Text: Chat-bubble or UI-style captions

## Production defaults
- Engine: `paper-cutout` (see its SKILL.md for the API). 1920x1080 (or 1280x720 on slow CPUs), 24 fps.
- Instant prompt: Make it in a blocky toy-avatar look: characters built from rigid rounded boxes (torso, head, 2 arms, 2 legs) in flat saturated plastic colours with a glossy highlight, a flat baseplate world, floating nameplates and a slow orbiting camera. Original avatars only: no real game characters, logos or UI marks.
- Palette: Primary-toy palette: saturated red, blue, yellow, green plus light grey baseplate; no gradients except a soft plastic sheen; every limb and torso is a rounded box in one colour.
- Camera and motion: Third-person orbit around the hero (slow 8 s yaw), shallow top-down tilt, jump-cut to over-the-shoulder for dialogue; characters move on a 12-15 fps stepped walk with rigid limb swings; nameplate floats above each speaker.
- CPU: Build characters from rigid boxes (the paper-cutout joint rig without paper texture); add the plastic sheen in post (blur + gradient, ~25 ms per 1080p frame); keep the baseplate flat-coloured.
- Encode with `python render.py --encode --post=roblox` to apply the CPU post-filter (`src/style_engines/`).

## Known pitfalls
- The post-filter works on finished frames: it cannot add geometry (3D depth, real voxels). Build the right silhouettes in the engine first.
- Keep the reference's pacing and beat grid from `analysis/report.json`; a preset changes the look, not the timing.
- (Add pitfalls learned in later productions here.)
