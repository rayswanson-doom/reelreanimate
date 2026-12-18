# Project file contract (shared by the CLI and the App)

Each video gets one folder, `projects/<id>/`. The agent (Claude Code or Codex) and the App backend communicate only through these files,
so either agent can be plugged in, and the frontend only has to read files to draw its screens. **The agent must write files at the paths and with the fields given here.**
At the end of every turn, the server checks the JSON files that step is required to write (plan, production.json, review, fixes, critique): if the format is wrong, you are asked to rewrite it once in the same conversation, and if it is still wrong the step stops.

```
projects/<id>/
  job.json                 Managed by the App (the agent must not edit it): stage, agent type, session id, conversation log
  brief.md                 The user's original request (written by the App)
  inputs/                  Materials / audio files / LRC uploaded by the user (read-only)
  analysis/
    report.json            Output of analyze.py (measurements)
    fingerprint.json       Output of analyze.py: the Style Fingerprint (per-frame camera motion, the easing fitted per shot, the tension curve and climax shape, cut-to-beat alignment, cadence, colour),
                           fingerprint.png is a chart on the same timeline; format: see docs/COMPILER.md
    sheet_1fps.jpg         One-frame-per-second overview
    sheet_scenes.jpg       The middle frame of every shot
    STYLE.md               ← agent: style breakdown (for humans to read)
    peaks.json             ← agent: the reference video's climaxes (the 1–2 moments that give goosebumps); peak_<n>.jpg is its run of consecutive frames
    route.json             ← agent: style decision and the skill chosen
  plan.json                ← agent: the pre-production plan (the frontend's main screen)
  STORYBOARD.md            ← agent: the text version of the same plan
  assets/                  ← agent: assets fetched or made; ASSETS.md = licence record
  out/check/key_<n>_vs_ref.jpg ← agent: for each climax, the frame at the hit, at final-video quality, side by side with the same frame of the reference video (first in style_frames)
  out/check/style_*.jpg    ← agent: the "style-setting frames" from pre-production (2–4 images)
  out/check/*.jpg          Review frames from production
  out/video.mp4            ← final video
```

## route.json

```json
{
  "medium": "3d-photoreal",
  "style": "premium-product-3d",
  "engine": "blender-product-film",
  "confidence": 0.8,
  "why": ["one-sentence reason", "..."],
  "alternatives": [{ "style": "music-kinetic", "why": "..." }],
  "new_style_proposed": false
}
```

## plan.json

```json
{
  "version": 1,
  "title": "Video title",
  "logline": "One-sentence story",
  "style": "painted-story-mv",
  "engine": "painted-animation",
  "format": { "width": 1920, "height": 1080, "fps": 24, "duration_s": 30 },
  "music": { "source": "user | library | none", "file": "inputs/song.mp3", "bpm": 136, "offset": 0,
             "section": { "start_s": 100.84, "end_s": 131.7 }, "license": "user-provided", "note": "" },
  "look": { "medium": "hand-painted watercolour + wobbling ink lines", "palette": ["#2A2C52", "#FFD66B"], "typography": "", "texture": "paper grain",
            "color_arc": "cold dark room → glaring sunny day → warm golden room" },
  "borrowed_from_reference": ["one lyric line per shot (8 beats)", "the ending echoes the opening", "visualising a pun / homophone gag"],
  "characters": [{ "id": "zhai", "name": "Homebody (A-Zhai)", "design": "grey-purple mochi, messy hair, big round glasses, teal-green hoodie", "arc": "afraid of sunlight → steps outside" }],
  "shots": [
    { "id": "S1", "start_beat": 0, "end_beat": 10, "start_s": 0, "end_s": 4.41,
      "summary": "Plays video games in a dark room; closes the curtains after sunlight hits",
      "action": "…concrete actions, in chronological order…",
      "camera_note": "Medium shot, slow push-in; ends pushing toward the curtains (one human-readable sentence)",
      "transition_in": "Iris opens from the screen", "transition_out": "Push in to the gap in the curtains",
      "reads": ["beats 0–1.5: dark room and screen light", "beat 3.5: sunlight hits the face"],
      "ref_shot": 3, "ref_what": "Reference #3: slow push-in on one corner of the product in a black void, light sweeping left to right",
      "camera": { "move": "dolly_in", "lens": 85, "from": { "fill": 0.6, "angle": -14 }, "to": { "fill": 0.85, "angle": -4 }, "dof": "medium", "pace": "slow" },
      "text_overlay": [{ "text": "Tagline", "at": [1.0, 3.5], "position": "empty space on the left" }],
      "assets": ["A1"], "sfx": [], "notes": "" }
  ],
  "assets": [
    { "id": "A1", "kind": "image | icon | texture | sfx | music | font | footage", "purpose": "base texture for the poster on the wall",
      "status": "user | to_fetch | fetched | drawn_in_code | to_generate",
      "query": "paper texture", "source": "openverse", "url": "", "file": "assets/a1.jpg",
      "license": "CC BY 4.0", "attribution": "author / link" }
  ],
  "peaks": [
    { "id": "P1", "ref_peak": "P1", "shots": ["S8", "S9"], "build_from_s": 21.5, "hold_s": [23.6, 24.0], "hit_s": 24.0, "hold_after_s": 1.5,
      "build": "how the tension builds up", "hit": "the frame of the burst (subject, size, composition, colour, density)", "after": "how long it holds and how it winds down",
      "sound": "quiet for 0.4 s before the hit → the impact lands on the downbeat at hit_s", "techniques": ["white-flash fuse", "curtain reveal", "crowd filling the frame"],
      "emotion": "what the audience feels at this moment", "key_frame": "out/check/key_1.jpg", "key_frame_note": "self-assessment: where it already wins, where it still loses" }
  ],
  "style_frames": ["out/check/key_1_vs_ref.jpg", "out/check/style_1.jpg"],
  "open_questions": ["Add karaoke subtitles? An LRC is needed"],
  "changelog": ["v1: first version"]
}
```

Rules:
- Write the timing of `shots` in both forms (beats and seconds); without music, `start_beat/end_beat` may be omitted.
- Every shot needs `ref_shot`, `ref_what` and `camera` (a shot-by-shot comparison with the reference video; write camera in a spec the engine can consume directly).
- Shots listed in `peaks` are marked `"hero": true` in shots; a hero shot's action is written down to the frame level (anticipation, burst, hold).

## analysis/peaks.json

```json
[ { "id": "P1", "from": 24.0, "hit": 26.0, "to": 29.0, "strip": "analysis/peak_1.jpg",
    "build": "…", "hold": "…", "hit_what": "…", "after": "…", "sound": "…",
    "techniques": ["…"], "why_it_works": "one sentence" } ]
```
The leads come from `audio.peak_candidates` and `flashes` in report.json, but you must confirm by looking at the consecutive frames from clip_strip.py.
- Line 1 of `analysis/STYLE.md` states the medium (2d-painted · 2d-vector · 3d-stylized · 3d-photoreal · live-action).
- Write the review result to `out/check/review.md` (6 items per shot, scored 1–5) and `out/check/compare_*.jpg` (produced by compare.py).
- Each time the plan is revised on user feedback: `version` +1 and add one line to `changelog` saying what changed.
- Assets with `status: to_fetch` must be fetched during pre-production (becoming `fetched` with a `file` and `license`), so the user can see them before approving.

## Production-line files (after approval)

```
build/production.json            Director: { cast_sheet, characters, chunks: [{id, shots}], shot_files, how_to_preview, how_to_render, shared_readonly,
                                 prerender: { cwd, cmd containing {start} {end} } ← only written for engines with a frame cache; after each chunk passes review, the system automatically renders that chunk's final frames in the background }
build/score/film.json            Motion Score (docs/COMPILER.md): { version, fps, bpm, offset, duration, cues: { name: time } }
build/score/shots/<shot>.json    One file per shot: { id, start, end, ref_shot, cadence, camera: { base: {x,y,zoom,rot}, moves: [{ at, dur|until, to|by, ease, from_ref }], shakes, drift },
                                 tracks }; time notation "B12-2f", "P1_hit+1b", "S+0.25s"; motion_score.py validate / predict / compile
out/check/score_predict.json     motion_score.py predict: the per-shot camera motion predicted without rendering vs the reference video (camera_score, findings)
out/check/score_optimize.json    motion_score.py optimize: per-group before/after cost and changes (which camera move was changed and what; the original value is recorded in "tuned")
out/check/score_tuned/           The proposal from optimize (same format as build/score); it is written back to build/score only with --apply
out/check/cast/sheet_<character>.jpg   One setup sheet per character (front / 3/4 / side / expressions / poses); sheet.jpg = all characters side by side
build/assets/cast/<character>.js      One definition file per character (with multiple characters, each gets its own review + fix group running in parallel, so they cannot share one file)
out/check/cast/review_<character>.json / fixes_<character>.json  Per-character review and fixes (items that require changing the shared skeleton get status: shared, and the director changes them in one place)
out/check/cast/review.json       Character review: { pass, issues:[{character, what, issue, fix}], verified_fixes, needs_user }
out/check/cast/fixes.json        The director's character fixes: [{ issue, change, before, after, status }]
out/check/shots/<Cn>.done.json   Production agent: { shots:[{ id, sheet, crops, notes }] }
out/check/shots/<shot>_sheet.jpg Stills/strip for each shot; <shot>_crop_*.png are full-resolution character crops
out/check/shots/<Cn>.review.json Shot review: { shots:[{ id, pass, issues:[{time, where, issue, fix}] }], verified_fixes, needs_user }
out/check/shots/<Cn>.fixes.json  Production agent's fixes: [{ shot, issue, change, before, after, status: fixed|cannot|shared }]
out/check/critique.json          Final critique: { pass, peaks:[{id, ours, ref, strip, verdict: ours_better|equal|ref_better, why}], scores, score_notes,
                                 shots:[{id, score, why}], must_fix, needs_user, verified_fixes, nice_to_have, summary }
                                 A critique with any climax marked ref_better does not pass (the system automatically adds it as a must-fix)
out/check/fingerprint.json       compare.py: the Style Fingerprint of our final video (shot id = the plan's shot id)
out/check/style_distance.json    compare.py: the measured distance from the reference video { overall, components:{tension, peaks, camera, rhythm, look, frames: {score…}},
                                 shots:[{id, ref_shot, camera, look}], findings:[{component, where, severity: major|minor, text}] }
out/check/fingerprint_overlay.png The reference video's tension and camera speed (aligned to our timeline by DTW) overlaid on ours
out/check/motion/motion.json     motion_check.py: hard cuts, long stills, black frames, white flashes, a hard cut to black at the end (each with a before/after frame strip)
out/check/fixes.json             The director's fixes to the final video: [{ issue, shot, time, change, before, after, status }]
analysis/lyrics/subs.lrc|.json   The lyrics pasted by the user, with the automatic alignment result (each line's time and match score)
```

- `needs_user`: things only the user can supply (lyrics, their own character design sheet, a logo…). These **are not defects and do not trigger revision**; the system pauses and asks the user to provide them or skip.
- Every "fixed" item needs full-resolution before/after crops; the next review round checks those first, and anything claimed fixed but not actually fixed is sent back as is.
- plan.json gains `required_inputs: [{ id, kind, label, why }]`: these must be provided or skipped before the plan is approved.

## assets/ASSETS.md

Each external asset gets one line: `file name | source site | original URL | licence | author/attribution`. It is appended automatically by `scripts/fetch_assets.py get`. (The table header is `File | Source | Original page | License | Attribution`.)
