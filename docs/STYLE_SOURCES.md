# Style preset sources

The six instant presets (`anime`, `roblox`, `minecraft`, `pubg`, `pixar`, `paper-cut`) are **original implementations**. This
file records exactly what came from where.

## Copied or adapted from `edenfunf/reelmimic`
Repository checked: <https://github.com/edenfunf/reelmimic>, audited commit `0c3bfa108fbd1eb096756d7e863c85240aec08fa`
(see `SOURCE_AUDIT.md`). Licence: **MIT** (`LICENSE`, "Copyright (c) 2026 ReelMimic contributors"), which allows reuse with the
notice kept. The upstream repo has no `docs/STYLE_SOURCES.md` of its own (the URL returns 404), so none was copied.

| In this repo | Upstream path | Change |
|---|---|---|
| `.claude/skills/video-clone/SKILL.md`, `CONTRACT.md`, `styles/*.md` (existing ones) | same | translated to English, `render.mjs` -> `render.py` |
| `.claude/skills/video-clone/scripts/analyze.py` | same | hardened (tool lookup, audio fallback, structured errors); see git history |
| `.claude/skills/video-clone/scripts/fingerprint.py`, `compare.py` | same | unchanged logic |
| `.claude/skills/anime-cel/**` | same | `render.mjs`/`package.json` removed; scaffolded by `src/engine_setup.py` |
| `.claude/skills/paper-cutout/**` (paper cut-out stop-motion) | same | same as above |
| `.claude/skills/pixel-art/**` | same | same as above |

Presets map to these engines (`src/style_presets.py`): anime -> `anime-cel`, paper-cut and roblox -> `paper-cutout`,
minecraft -> `pixel-art`, pubg and pixar -> `anime-cel` with a soft/grade override. HyperFrames is **not** used by any preset.

## Written new for this repo (no external code)
`src/style_presets.py`, `src/style_engines/*.py`, `.claude/skills/video-clone/styles/{anime,roblox,minecraft,pubg,pixar,paper-cut}.md`,
`.claude/skills/video-clone/scripts/audio_dsp.py`. They use only libraries that are already dependencies: NumPy (BSD-3),
OpenCV (Apache-2.0), Pillow (HPND), SciPy (BSD-3), imported, not copied.

| Preset | Technique implemented (original code) |
|---|---|
| anime | bilateral smoothing + luminance banding (cel), Canny ink outlines, radial speed lines, impact flash |
| roblox | per-channel posterise, soft specular sheen + edge bevel highlight, rounded nameplate overlay, orbit-camera curve |
| minecraft | block pixelate (INTER_AREA down, nearest up), k-means palette limit, per-block bevel + overhang ambient occlusion |
| pubg | desaturate + teal/orange split-tone, vignette, seeded per-frame grain, handheld shake and recoil curves, compass strip |
| pixar | three-stop light multiplier (warm key, cool fill, bounce), rim light from luminance gradient, layered blur DOF + bokeh discs, cubic ease |
| paper-cut | deckled alpha edges, depth-scaled soft shadows, fibre grain, warm lamp vignette, 12 fps step time + placement jitter |

## Not used
No other GitHub repository was searched for, verified or copied. The task allowed looking for open-source cel-shading or voxel
helpers, but none was needed, and unverified or unlicensed code was not guessed at. If one is added later, list repo, licence,
commit and files here first.

## Trademarks
Roblox, Minecraft, PUBG and Pixar are trademarks of their owners. The presets only name a *visual genre* so users can ask for
it. They ship no logos, characters, maps, textures or UI art from those products, and the prompts tell the agents to invent
original characters and assets.
