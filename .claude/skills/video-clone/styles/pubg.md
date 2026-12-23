---
name: pubg
engine: anime-cel
medium: 2d-cel
priority: 55
preset: true
---
# PUBG (instant style preset)

Chosen with one click in the studio (or `style_preset=pubg` when creating a project); it overrides the router. The look is an **original 2D approximation** of the genre's visual language: no logos, characters, maps or assets from any game or studio.

## Recognition features
- Visuals: Desaturated olive/teal grade, grain, vignette, HUD compass/minimap/kill feed, tracer and muzzle-flash accents
- Editing: Handheld shake, recoil kicks, whip-pans, slow dolly to cover
- Text: Minimal HUD text, short callouts

## Production defaults
- Engine: `anime-cel` (see its SKILL.md for the API). 1920x1080 (or 1280x720 on slow CPUs), 24 fps.
- Instant prompt: Make it a gritty tactical battle-royale look: desaturated olive/khaki palette with teal shadows, heavy vignette and film grain, handheld camera shake and recoil kicks, compass strip / minimap / kill-feed HUD overlays, small realistic-proportion silhouettes. Original soldiers, maps and HUD art only: no real game assets or marks.
- Palette: Desaturated olive, khaki, concrete grey and washed sky; teal shadows, warm highlights; muzzle flashes and tracers are the only saturated colour; heavy vignette and 35 mm grain.
- Camera and motion: Handheld shake (1-3 Hz, 4-8 px), recoil kick on each shot, slow dolly toward cover, whip-pans between squads; top compass strip, minimap corner and kill-feed lines as HUD overlays.
- CPU: Grade + grain + vignette cost ~30 ms per 1080p frame in numpy; seed the grain per frame; draw HUD once as a cached RGBA layer and alpha-composite.
- Encode with `python render.py --encode --post=pubg` to apply the CPU post-filter (`src/style_engines/`).

## Known pitfalls
- The post-filter works on finished frames: it cannot add geometry (3D depth, real voxels). Build the right silhouettes in the engine first.
- Keep the reference's pacing and beat grid from `analysis/report.json`; a preset changes the look, not the timing.
- (Add pitfalls learned in later productions here.)
