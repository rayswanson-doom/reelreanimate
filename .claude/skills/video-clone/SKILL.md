---
name: video-clone
description: Reference-video style cloner. The user supplies a reference video (a local file, a screen recording, or a YouTube/URL) plus a one-line request ("make a video in a similar style, themed around…"); this skill breaks down its editing and visual style, decides which style family it belongs to, hands off to the matching production skill, writes the storyboard, makes the animation, self-reviews frame by frame, outputs an MP4 and revises it from feedback. Use whenever the user supplies a reference video or link and asks for a video "like this", "in this style", "clone/模仿/參考這支的風格/剪法", or asks to add a new video style to the registry.
---

# video-clone: reference video → style breakdown → generate a new video

This skill is the conductor. **Write every output using the file names and fields in `CONTRACT.md`** (the App frontend reads those files directly to draw its screens; when used from the CLI, write them the same way so it can be hooked up to the App later).
Inside the App, each turn only does the stage it is assigned (breakdown / plan / revise plan / generate / revise final video); **do not start real generation before the user has approved the pre-production plan**.
When the user has no assets, first use `scripts/fetch_assets.py` to look in licence-safe sources (Openverse CC0/CC BY, Pixabay, Freesound); if that is not enough you may search the web yourself. For every asset, record the source, author and licence in assets/ASSETS.md; mark assets with unclear licences "licence unconfirmed" and tell the user.

It draws nothing itself. Its job is to break down the reference video, pick the right production skill, guard quality, and keep the user aligned.

**The goal is to astonish, to give people goosebumps, not merely "no mistakes".** Astonishment comes from climax design: find the 1–2 moments that move people in the reference video and design our corresponding climaxes
(build-up → held breath → a burst landing on the downbeat → hold), concentrate effort on those shots, and always compare against the reference video side by side using consecutive frames, never single frames.
Follow this document for the process; after every stage, tell the user in a sentence or two where you are.

## 0. Intake

The user will provide:
- **Reference video**: a local file, a screen recording, or a URL (YouTube etc.). URLs are downloaded with the yt-dlp built into analyze.py, for style analysis only.
- **Request**: theme / main thread / emotional direction / length / aspect ratio. Use defaults for anything unstated (30 seconds, 16:9); do not fire off a long list of questions at once.
- (Optional) **Music audio file** and **LRC lyrics file**.

Create a new project at `projects/<short-id>/`; put the analysis results in `projects/<id>/analysis/`.

## 1. Break down the reference video

```bash
python .claude/skills/video-clone/scripts/analyze.py "<file or URL>" --out projects/<id>/analysis
```

It handles automatically: UI cropping for phone screen recordings, black bars, cut detection, average shot length, BPM and beat points, opposite-phase left/right channels (common in recordings), loudness normalisation, the liveliest 30-second section,
and **the camera motion of every shot (shot_details: push-in / pull-out / pan / orbit / static + fast or slow) and frame statistics (brightness, contrast, dark-area ratio, saturation, dominant colours)**; `look_summary` is a summary of the whole video.

Then **open `sheet_1fps.jpg` and `sheet_scenes.jpg` with Read and actually look at them**, and together with `report.json` write `analysis/STYLE.md`:
- **Medium** (required, on the first line): 2d-painted (watercolour / ink line) · 2d-crayon (crayon / coloured-pencil picture book) · 2d-vector (flat vector, motion graphics) · 2d-pixel (pixel art) ·
  2d-paper (paper cut-out / stop motion) · 2d-lineart (whiteboard / hand-drawn line-art explainer) · 2d-cel (Japanese anime cel) · 3d-stylized · 3d-photoreal · live-action. This is a hard requirement for choosing a skill
- Shot list: organise `shot_details` into a table (number, seconds, content, camera motion and speed, light/dark); the plan will be checked against this table shot by shot
- Palette and colour arc, character design language
- Editing: number of shots, average shot length (in seconds and beats), whether cuts land on the beat, kinds of transitions
- Narrative structure: whether there is a story, whether the ending echoes the opening, whether there are recurring symbols (motifs), how the jokes are designed
- How subtitles / text are used
- If production tools or open-source project links appear in the frame, note them down (they may be the matching skill itself)

**Find the climaxes**: `audio.peak_candidates` (the music builds up and then bursts) and `flashes` (white-flash frames) in report.json are the leads. For each candidate, use
`scripts/clip_strip.py analysis/source.mp4 --range a:b --out analysis/peak_<n>.jpg` to extract 12fps consecutive frames and actually look at them,
confirm the real hit, and write `analysis/peaks.json` (format in CONTRACT.md): how it builds up, whether there is a held breath, what happens on the frame of the hit, how long it holds, the sound, the techniques used, and why it moves people.

Report the breakdown to the user concisely (one table + 3–5 "keys to why this one looks good" + where the climaxes are and what they rely on).

## 2. Pick a style → pick a production skill

Read every `*.md` under `styles/` (except `_TEMPLATE.md`). Each file's frontmatter has `engine` (which skill to hand off to), `medium` and `priority`, and the body has "Recognition features".
**Skip any style whose `engine` folder `.claude/skills/<engine>/` does not exist** (the user has not installed that engine, e.g. the Remotion skills that the open-source edition does not ship).
- **Filter by medium first**: only consider styles whose `medium` matches the reference video's medium; if no style has the same medium, pick the closest medium and explain in why (live-action reference video → recreate it with the closest 2D medium, and tell the user).
  **Currently only 2D is made** (the 3D track is paused; styles in `styles/_disabled/` do not take part in selection). When the reference video is 3D / photoreal, pick the closest 2D style and
  recreate its rhythm, camera moves, composition, lighting mood and title-card techniques (e.g. black background + glow, slow push-in, two-tone grey-and-white taglines), and state plainly in route.json's why and in your report
  "the reference video is 3D; this one recreates it in 2D" — do not downgrade silently.
- Among styles of the same medium, score STYLE.md against the recognition features and choose the best fit; break ties by priority.
- When the user explicitly specifies a style or tool, follow the user.
- **None fits**: pick the closest engine and make it, then after finishing add a new style file following `_TEMPLATE.md` so next time it can be matched directly (tell the user what was added).
- Tell the user: which style it was judged to be, which skill is used, and why.

Then **load that engine skill** (Skill tool); from here on, its instructions govern the production details, and obey that style file's "Production defaults" and "Known pitfalls".

## 3. Music (only for styles that have music)

- Use the audio file the user provides. If there is none, ask the user to provide one (it may be a file they obtained legally or a screen recording of audio); do not download commercial songs yourself.
- Run analyze.py again on that audio file (`--out projects/<id>/analysis/song`) to get the BPM, beat points and the liveliest section.
- If the report has `silent: true` → ask the user to re-record (the Windows Snipping Tool needs "system audio" turned on); `phase_inverted: true` or a noise floor > -45 dB → usable for now, but tell the user the audio-quality ceiling and recommend a proper audio file.
- Cut a section from a bar line: `ffmpeg -ss <start> -t <len> -i audio.wav -af "loudnorm=I=-14:TP=-1.5,afade=t=in:d=0.08,afade=t=out:st=<len-2>:d=2" -c:a aac -b:a 192k assets/clip.m4a`, so that second 0 lands on a beat (offset = 0).
- Write all shot times in "beats"; changing the audio only requires changing BPM/offset.

## 4. Storyboard

Write `projects/<id>/STORYBOARD.md`: logline, world and colour arc, motif, the protagonist's emotional arc, and a shot table (beats · transition in · event · reaction · camera movement).
Learn the reference video's **techniques** (rhythm, transitions, composition, motif, echo structure, joke design); the content and characters are entirely original.

**Shot-by-shot comparison (the core of cloning a style)**: first split the reference video's shot list into sections (opening, each selling point, curtain call…); each of our shots must correspond to one reference shot:
each shot in plan.json fills in `ref_shot` (the reference shot number), `ref_what` (what technique that shot used), and a concrete `camera` (a spec the engine can use directly:
kind of camera move, lens focal length, fraction of the frame the subject fills (fill), which part is shot (region), depth of field, start and end angles). The kind and speed of camera move must match the reference shot (if the reference is a slow push-in, ours is a slow push-in;
if the reference moves in almost every shot, we cannot have dead static shots either). The proportion of pure title cards, the light/dark ratio and the average shot length must be close to the reference video (within ±30%).
When done, self-check: compare the plan's shots with `shot_details` row by row; fix any that disagree, or write the reason in notes.

**Design the climaxes first**: the plan.json `peaks` correspond to analysis/peaks.json; spell out the build-up, held breath, the hit (hit_s on the beat), the hold, the sound and the techniques (not a single one the reference used may be missing);
mark the shots inside peaks with `hero: true`. Before approval, bring the frame of each hit to final-video quality and put it side by side with the same frame of the reference video as `out/check/key_<n>_vs_ref.jpg`,
and put it first in style_frames for the user to see; if it is weaker than the reference video, keep revising, do not hand it over.

**Variety**: the same scene + the same camera position must not exceed 40% of the video's length, and change scene or viewpoint between climaxes; in the build-up, something new must appear on screen every 1–1.5 seconds, do not hold one composition waiting for the hit.
There must be an emotional arc (wants something → waiting or obstruction → gets it at the climax), not just energy going up.

Show the user the storyboard with a short explanation; if the user has said "you decide", just start making it.

## 5. Production: clear one gate at a time, do not pile up review until the end

Catch defects where they are produced, so later work does not keep stacking on top of something broken. The App dispatches agents in this order (when the CLI runs alone, do it yourself in this order too):

1. **Before plan approval**: plan.json's `required_inputs` lists the things only the user can give (lyrics text, their own character design sheet, product photos, a logo).
   The plan cannot be approved until they are provided or skipped, so production will not later stall on "missing lyrics".
2. **Director build**: shared assets, character definitions, chunking (`build/production.json`, 2–5 shots per chunk), and the **Motion Score** (`build/score/`):
   `scripts/motion_score.py from-ref` turns each reference shot's measured camera motion (duration, amount, fitted easing) into data; the director adjusts composition targets according to the plan,
   `predict` predicts the gap from the reference video without rendering, and `compile` produces what the engine loads. Shot files use `Score.cam(id, t)` to get camera motion and `Score.cue()` / `Score.beat()` to get times; never hand-write them.
3. **Character gate**: first produce the character setup sheet (front view, 8+ expressions, 6+ poses this video will use) → a fresh-conversation reviewer checks full-resolution crops against the human-eye checklist → fix if it fails, and only start the shots once it passes.
   2D vector characters always use `assets/vector_rig/` (skeleton + single unified outline; see its README); never assemble the head, body and arms separately from circles and rectangles.
4. **Chunked production + immediate review**: several production agents work on different chunks in parallel; as soon as each chunk is done, a fresh reviewer looks at that chunk's per-shot sheets, strips and character crops,
   and if it fails it is sent back to the same production agent to fix (up to 3 rounds).
   Hero shots may use custom poses, exaggerated deformation, impact frames, smears, rays of light, particles and camera shake; when done, use clip_strip.py `--vs` to compare frame by frame side by side with the reference climax.
   **Never use a white flash or a transition to cover an action you could not make or a moment that should be seen.** Judge motion only from 12fps consecutive frames (skipped frames, teleporting, failing to move when it should, stiff whole-block rotation).
5. **Assembly** (run `motion_check.py` to catch black frames, a hard cut to black at the end, unintended stills; confirm there is an audio track) → **final critique**: first the **climax showdown** (our climax vs the reference climax, consecutive frames side by side),
   if we lose to the reference video we cannot deliver; scores use the reference video as the yardstick (4 = does not look cheap beside the reference video), each item with evidence, scored shot by shot; then look at seams, continuity, rhythm and subtitles, and verify every earlier "fixed" item.

Human-eye checklist (used at every gate): all limbs attached to the body, a neck, no seams or double outlines, consistent with the character setup sheet, consistent line width, no clipping, the subject large enough, text clearly legible,
no colour banding or flicker, motion has anticipation and follow-through. If it is hard to see, crop and zoom in and look again.

**Fixes must come with evidence**: every "fixed" item is written into fixes.json with full-resolution before/after crops; the reviewer checks them first, and anything claimed fixed but not actually fixed is sent back as is.
**needs_user**: things only the user can supply (lyrics, design sheets…) are not defects; write them into `needs_user`, and the system will pause and ask the user to provide them or skip, rather than re-fixing endlessly.

After output, report: the path, length, resolution, a one-sentence description of each shot, and **honestly list the parts that are not done or are stand-ins**.

### Lyric subtitles
The user pastes lyric text in the App (or places `inputs/lyrics.txt` / `.lrc`), and it is timed automatically against the audio file they provided:
`python .claude/skills/video-clone/scripts/align_lyrics.py <audio file> inputs/lyrics.txt --out analysis/lyrics/subs.lrc [--start s --end s]`
(faster-whisper word timings are used only as a measuring stick; the text is always what the user pasted; it outputs .lrc and .json, with a match score per line, and low-scoring lines are interpolated from their neighbours).
Subtitles may only come from these files; do not transcribe by ear or write lyrics yourself.

## 6. Revise from feedback

The user will give feedback like "something is off at second N". Change only the corresponding shots, re-render just that section's frames (painted-animation: delete the matching range in `out/frames` and rerun with `--frames`), and re-encode.

## Rules

- **Characters**:
  - **Characters the user owns can be used directly**: when the user provides a design sheet for their own character / mascot (placed in inputs/), build it from that and keep the look consistent; do not swap in an original.
    **The design sheet is the spec**: measure proportions, eyes, hands and feet, and colours from the sheet (do not modify the engine's built-in character of the same name), bind accessories to the face anchors; the character gate, shot review and critique must all compare the design sheet and the frames side by side.
  - **Characters the user names can be used directly**: look up its look (clothes, hairstyle, accessories, palette) on the web and follow it; do not refuse or swap in a "lookalike original".
  - When the user has not specified a character, use an original character.
- **Lyrics**: only use the LRC / lyric text the user provides; do not write out lyrics yourself; do not quote lyric content in storyboards or reports either.
- **Reference video**: learn only the style and techniques; do not copy its frames, characters, logos or assets.
- **Media**: currently only 2D is made (the 3D track is paused, see step 2); what is not done is generating live-action footage or real people's faces.
- **The user's own product**: when the user provides product photos, rebuild the product from them (blender-product-film's prep_product.py). Taglines and selling points use only what is printed on the product or what the user supplies; do not invent specs or numbers; other brands' names and logos do not go into the video.
- For details that are uncertain but do not affect the direction, start with a reasonable default, and list them after finishing so the user can adjust.

## Adding a new style

When the user wants to add a style: copy `styles/_TEMPLATE.md` to `styles/<name>.md`, fill in engine (it must be a skill already installed under `.claude/skills/`; if there is none, first help the user find and install a trustworthy open-source skill, scanning its scripts before installing), then fill in the recognition features, production defaults and known pitfalls. Whenever production hits a new pitfall, go back and add it to "Known pitfalls" in the matching style file.
