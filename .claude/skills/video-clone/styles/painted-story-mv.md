---
name: painted-story-mv
engine: painted-animation
medium: 2d-painted
priority: 80
---
# Hand-painted watercolour story MV (one song carries one small story)

## Recognition features
- Visuals: flat 2D, ink lines that wobble slightly (boil), watercolour fills and paper grain, characters are simple geometric shapes with emoticon-style marks (! ? sweat drop, heart)
- Editing: one lyric line ≈ one shot (commonly 8 beats), and every seam has a designed transition (brush wipe, iris, curtain, morph continuation)
- Sound: the whole song drives the rhythm, no narration
- Text: almost no text apart from karaoke subtitles; there are often visual gags built on "lyric puns / homophone jokes"

## Production defaults
- 1920×1080 (for a vertical request, compose for 1080×1920 but the engine canvas is fixed at 16:9 → centre the composition in the camera framing and crop after output), 24 fps, 30 seconds by default
- **Characters are always original**: start from `../assets/cast_rig.js` (rig() + two example characters zhai()/hua() + props), copy it to the project's `src/cast.js` and then adjust the look;
  never use the engine's built-in characters or any existing character directly
- Express all times in beats: `const B = n => OFF + n * BEAT`, with BPM/offset filled into `src/config.js` from analyze.py's report
- Storyboard format: Logline / World + colour arc / Motif / emotional arc / shot table (beats, transition, event, reads); the ending must echo the opening

## Known pitfalls
- `emotions()` mixes col/dk/lt starting from the engine's default colours → cast_rig.js's rig() already ignores these three values (unless `ownCol: true` is passed)
- The engine's tints (flush/rosy/pale) are tuned for orange characters and shift the colour on other base colours → add `{ tintK: .25 }` in the emotion key to tone them down
- Do not use the names of engine functions as local variables (e.g. `const hat = …` breaks `hat()` with "hat is not a function")
- Characters in wide shots tend to be too small: for a medium shot u≈24–30 and camera zoom ≥ 1.3; produce an overview sheet first each time to check
- A handheld prop drawn inside the arm hook rotates with the arm; for ones that must stay upright (an umbrella), draw them in world coordinates
- Very large `fill` shapes (much bigger than the canvas; sky and ground drawn with `fill` + `bleed`) draw a semi-transparent band of watercolour-edge noise through the middle of the frame when the camera zoom < 1 → use only `wash` for large background colour areas, and for depth stack a few smaller `wash` pieces or use `glow()`
- render.py `--frames --workers=6` occasionally times out navigation on Windows (font loading) → use `--workers=3`, and rerun if it fails (it resumes)
