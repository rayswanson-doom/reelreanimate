"""Phase prompts (English). Each agent turn does exactly one step and writes the files CONTRACT.md defines; the server
advances only when those files exist. Same prompts for Claude Code and Codex (skills are referenced by path).

Templates use ``<<name>>`` placeholders (JSON examples contain plenty of braces); ``fill()`` substitutes them.
"""
from __future__ import annotations

import json
import shlex
from typing import Any, Callable

from .paths import SKILL
from .store import python_cmd

Vars = dict[str, Any]


def fill(text: str, **kw: Any) -> str:
    for k, v in kw.items():
        text = text.replace(f"<<{k}>>", str(v))
    return text


def py_command() -> str:
    return " ".join(shlex.quote(x) if " " in x else x for x in python_cmd())


RULES = fill("""Rules: characters the user supplies in inputs/ can be made as given. **Characters the user names in the brief or the chat (a mascot, a cartoon character, say) may be used directly**:
look up their design yourself (outfit, hair, accessories, palette) and follow it; do not refuse or swap in a "lookalike original". All other characters and all imagery are original; no third-party brand logos.
Lyrics may only come from text the user provides (inputs/lyrics.txt or an .lrc; timed ones are in analysis/lyrics/subs.lrc). Never write out, transcribe or quote lyrics yourself.
You may find external assets yourself (images, sound effects, music, fonts, reference material): first use the license-safe sources in <<SKILL>>/scripts/fetch_assets.py, then web search if that is not enough.
For every asset write its source URL, author and license into assets/ASSETS.md; mark unclear licenses "license unconfirmed" and say so in your report. Do not download commercial songs or other brands' logos.
Boundaries: only change files inside the repo (never the user's shell config such as ~/.bashrc, environment variables or system settings);
only end processes you started yourself (never pkill/taskkill with wildcards on Chrome, python and so on: other agents and projects use them).""", SKILL=SKILL)

REF = "analysis/proxy.mp4 (use analysis/source.mp4 only when there is no proxy.mp4; report.json's \"analysed\" says which)"

DESIGN = """**The character design the user gives (the image in inputs/) is the spec**: silhouette proportions (width:height), eye position and size, number/position/thickness of limbs, palette all follow the image.
  Do not "correct" it from the engine's built-in character of the same name or from memory. Accessories (hat, headphones, sunglasses, hairstyle) sit on the right part (sunglasses on the eyes, headphones on both sides of the head), turn with the body, and never sit on top of the head covering the body;
  upside-down, stretched, squashed and close-up poses must still read as the same character.
  Accessories must not change how the silhouette reads: a large dark headband or hat is read as hair or another body part, so keep it thin, give it a highlight or a colour that contrasts with the body; check again in close-ups."""

WOW = fill("""**The goal of this film is to amaze, to give people goosebumps**, not to be "free of errors". Amazement comes from designing the climax, not from spreading effort evenly:
- Climax = build-up (tension stacks upward) -> breath-hold (quiet, stillness, narrowing; about as long as the reference's breath-hold (+-30%); a near-empty frame never lasts over 1.2 s) -> burst (lands on a strong beat: composition, colour, motion and sound flip together) -> hold (let the emotion land for >= 1 s; do not cut away at once).
- The burst must be *visible*: a big, clear subject (on the hit frame and the hold after it the hero fills at least 30% of the frame height; to show scale with a wide shot, keep the hero in the foreground or magnified at centre, never a tiny dot in the distance), image density as full as the reference's hit; flashes, irises and transitions may only be fuses, **never use a flash or transition to cover the moment that must be seen** (the hug, the reveal, the expression).
- Concentrate effort on the hero shots in plan.peaks: custom poses, exaggerated deformed faces, impact frames, smears, light/particles, camera shake, colour flips, sound (charge-up, impact, the quiet before the hit). Whatever the reference's hit uses, we use at least as much.
- Judge hits only from consecutive frames, never from a single still: python <<SKILL>>/scripts/clip_strip.py <our video> --range a:b --vs <<REF>> --vs-range c:d --out ... (reference on top, ours below, frame-aligned).
- Amazement also needs variety: the same scene + same camera position may not exceed 40% of the film; between two climaxes change scene, viewpoint or colour world; in the build-up something new (camera move, composition, new element) must appear every 1-1.5 s, never one composition held for 3 s waiting for the hit.""", SKILL=SKILL, REF=REF)


def engine(p: Vars) -> str:
    return fill("""After plan approval the production engine is frozen as a snapshot at <<dir>>/build/engine/<engine>/ (SNAPSHOT.json): always use the SKILL.md and scripts inside the snapshot.
The tools themselves (.claude/skills/) are read-only; to change an engine, copy it into build/ and edit it there, and write the pitfalls, fixes and suggestions to merge back into the skill in out/lessons.md.""", dir=p["dir"])


SPEED = fill("""Efficiency rules (no check may be skipped; just do not waste time):
- For HyperFrames projects always take screenshots with python <<SKILL>>/scripts/hf_frames.py <build folder> --at t1,t2,... [--crop x,y,w,h --tag name] [--range from:to:step] --out <folder> [--sheet file]:
  one call computes every time you need this round (all shots together); crops are cut from the full-resolution frame, never re-rendered with --zoom; moments whose frame did not change come from the cache.
- Commands that need waiting (renders, screenshots) run in the Bash foreground with the timeout set to 600000; **never push them to the background and then sleep and guess**.
- **When your turn ends, every process you started is shut down**, and nobody notifies you when a background task finishes. So a render that may take over 9 minutes must be split, each part finished in the foreground:
  for a resumable engine (python render.py --frames) repeat the same command or split with --range until the frame count is complete, then encode;
  never end the turn with a background render still running; output files you must write (such as out/video.mp4) must exist before the turn ends.
- Decide which times to look at first and capture them in one go, not one by one; after fixing a batch of problems re-capture once to verify.""", SKILL=SKILL)

LANG_NAME = {"zh-TW": "Traditional Chinese", "en": "English", "zh-CN": "Simplified Chinese"}


def header(p: Vars, role: str = "director") -> str:
    lang = p.get("lang") or "en"
    reply = LANG_NAME.get(lang, "English")
    extra = "" if lang == "en" else (
        f"\nThe user's interface language is {reply}: your report and the human-facing text in the plan (plan.json, STORYBOARD.md) are written in {reply}; "
        "the language of subtitles and narration in the film follows the user's request.")
    return fill("""You are the <<role>> agent of the "Style Clone Video Studio". Your working directory is the workspace root.
This project's folder: <<dir>> (all paths below are relative to it unless they say workspace root)
Read first: <<SKILL>>/SKILL.md (process and rules) and <<SKILL>>/CONTRACT.md (file formats, which you must follow).
The Python command on this machine is `<<py>>`: wherever below (or in the skill documents) it says python, including `python render.py`, run it with that command instead.
Do only the step named below in this turn, stop when done, and finish with a 3-6 line report in <<reply>> (do not paste whole files).<<extra>>
<<RULES>>
<<SPEED>><<preset>>""", role=role, dir=p["dir"], SKILL=SKILL, py=py_command(), reply=reply, extra=extra, RULES=RULES, SPEED=SPEED,
        preset=("\n" + p["preset_block"]) if p.get("preset_block") else "")


FRAMES = {
    "fine": "for every pose or expression change and every character entrance/exit, look at every frame of the film for 0.25 s before and after",
    "standard": "for pose or expression changes and entrances in the hero shots (plan.peaks), look at every film frame for 0.25 s before and after (other shots: the 12fps strip)",
    "fast": "for the hero shots, look at every film frame for 0.25 s before and after the hit (other shots: the 12fps strip)",
}


def bar(p: Vars) -> str:
    return {
        "fast": """Quality mode: **Fast** (the user chose speed and can upgrade and fix later). Blockers are only hard defects a viewer sees at a glance at normal speed: a character that does not match its design, body parts detached or floating, interpenetration,
broken frames / black frames / flicker, unreadable subtitles, a hero that cannot be found, a climax whose hit is missing; everything else (a pose change in one frame in an ordinary shot, composition or acting that could be better) is always polish.""",
        "standard": "Quality mode: **Standard**. A pose change in a single frame is a blocker in hero shots (plan.peaks); in other shots it is a blocker only if visible at normal speed.",
        "fine": "Quality mode: **Fine** (a film to be delivered): review at the strictest standard below; every frame of the hero shots must hold up frame by frame.",
    }[p.get("quality") or "fine"]


def eye(p: Vars) -> str:
    return fill("""Check by eye, place by place (always look at full-resolution zoomed screenshots; thumbnails hide problems):
- Characters: every body part connects (head-neck-body, shoulder-upper arm-forearm-hand, hip-leg-foot): no floating hands, no arms glued to the edge, no missing neck;
  no seam lines or double outlines at joints; proportions, palette, hairstyle and costume match the character sheet; line weight is consistent across the body; expressions are readable; a held object really touches the hand.
- Design image: when the user gave a character design (plan.characters[].design), compare it side by side with the character on screen: proportions, eyes, limbs, palette, accessory placement; any drift is a blocker.
  When raising an arm, turning or pointing, the silhouette must not show notches, missing corners or diagonal cuts (most visible in close-ups).
- Overlap and occlusion: characters and props do not pass through each other; depth order is right.
- Frame: the subject is big enough (in shots of emotion, dialogue or acting the hero fills at least 35% of the frame height and the face is clear; only a deliberate establishing wide shot is exempt), no large pointless empty areas;
  text does not cover the subject; subtitles must read when the whole picture is shrunk to phone width (about 390 px): glyph height at least 4.5% of frame height, with an outline or a translucent backing; no colour banding, dirt, broken or flickering or skipped frames; every transition seam is present.
- Motion: anticipation and follow-through, not mechanical; the look does not jump within a shot (glasses suddenly becoming sunglasses, say). **Motion can only be judged from consecutive frames**: every action (picking up, turning, sitting, jumping, expression change, prop movement)
  needs a 12fps consecutive strip; **<<frames>>** (the film fps is plan.format.fps; 12fps shows only some frames, and a pose change within one frame reads as normal motion: two real productions leaked skipped frames to the final review exactly this way). Look for: a pose/expression changing in one frame (no in-between), a prop teleporting, a hand that should move but does not, the whole figure stiffly sliding or rotating, an acting shot that is completely still for over 1 s.
- Never use flashes, transitions or cuts to cover an action that could not be done; if it cannot be done, add the pose to the shared character definition or choose an acting choice that can be done.""", frames=FRAMES[p.get("quality") or "fine"])


def qa_out(file: str, extra: str = "") -> str:
    return f"""Write {file} (JSON): {extra}
  "needs_user": [ {{ "kind": "lyrics|audio|image|text|other", "issue": "what is missing and why the director cannot do it alone" }} ]  <- only things that must come from the user go here; these are not defects and do not belong in the issue list
Every issue states: the shot, the second or position in the frame, what you see (specific), and the suggested fix (engine parameter or way of drawing). Do not list "things that cannot be done" as issues.
Every issue carries a "severity":
  - "blocker": a defect a viewer notices at normal speed and normal size (phone or full-screen desktop): severed limbs, floating parts, missing neck, seams, interpenetration, an action that reads with the wrong meaning,
    inconsistent characters, unreadable text, a subject too small, flicker or skipped frames, large empty areas or broken images.
  - "polish": a small flaw visible only when magnified several times, only in the character-sheet layout, or in a pose/angle this film does not use.
**pass = no blockers at all** (polish is still written and goes to the next production agent to handle in passing; it does not block progress).
From round 2: first verify the previous round's fixes; newly found problems fail the round only if they are blockers; do not hunt for new small flaws with a magnifier every round."""


def _j(v: Any, indent: int | None = None) -> str:
    return json.dumps(v, ensure_ascii=False, indent=indent)


def _style(p: Vars) -> str:
    return fill("""<<H>>

## Step: break down the style and pick a skill
The user's brief (brief.md):
<<brief>>

1. analyze.py has finished: read analysis/report.json and actually look at analysis/sheet_1fps.jpg, sheet_scenes.jpg and fingerprint.png.
   analysis/fingerprint.json is a measured time series: for each shot shots[].move (camera move kind, start, duration, amount, fitted easing ease.named / ease.bezier,
   overshoot, the shot's other_moves), cadence (one new picture per beat / per two beats: how many new pictures per second), the tension curve's peaks (build-up slope, breath-hold depth, how many frames the hit takes to land, how long it holds),
   rhythm (the share of cuts on beats and their phase). The numbers only point the way; the frames are the answer; but write the spec with measured values, never with words like "slowly pushing in".
2. Write analysis/STYLE.md: first line the medium; turn shot_details into a shot list table (the camera column holds the measured kind, duration and easing, e.g. "push-in +18%, 0.55 s, expo.out");
   write one line of cadence and one line of editing rhythm (share of cuts on beat); palette and colour arc, character design language, editing, transitions, narrative structure, subtitle use;
   finally list "the 3-5 keys to why this one works".
2b. **Find the reference's climaxes (the 1-2 goosebump moments)**: report.json's audio.peak_candidates (moments where the music charges then bursts) and flashes (white-flash frames) are only leads;
   for each candidate use clip_strip.py on the reference (<<REF>>) to pull 12fps consecutive frames from 2 s before to 2 s after (without --vs), save as analysis/peak_<n>.jpg, open it and confirm the real hit.
   Write analysis/peaks.json: [ { "id": "P1", "from": 24.0, "hit": 26.0, "to": 29.0, "strip": "analysis/peak_1.jpg",
     "build": "how tension is stacked before the burst (picture, camera, music)", "hold": "whether there is a stop or quiet before the burst, and how long", "hit_what": "what happens on the hit frame (composition, colour, subject size, image density)",
     "after": "how long it holds after the burst and how it closes", "sound": "what music and effects are doing", "techniques": ["white-flash fuse", "curtain reveal", "crowd fills the frame", "..."],
     "why_it_works": "one sentence: why this moment lands" } ]. A reference with no music still needs its strongest 1 moment (punchline burst, reveal, twist).
   Add a "Climaxes" section to STYLE.md summarising peaks.json.
3. Read <<SKILL>>/styles/*.md (skip _TEMPLATE.md and _disabled/; for now only 2D is made). When the reference is 3D pick the closest 2D style and say so plainly in why.
   Score the style and engine against the identifying features and write analysis/route.json (including medium). If none fits, choose the closest engine, set new_style_proposed: true,
   and write the proposed style file to analysis/proposed_style_<name>.md (the skills directory is read-only). When the user names a style or tool, the user's choice wins.""",
        H=header(p), brief=p["brief"], REF=REF, SKILL=SKILL)


def _plan(p: Vars) -> str:
    inputs = ", ".join(p["inputs"]) if p["inputs"] else "none"
    return fill("""<<H>>

## Step: pre-production plan
The user's brief (brief.md):
<<brief>>
Files the user provided (inputs/): <<inputs>>

1. Read STYLE.md, route.json, the engine's SKILL.md, and the style file's "production defaults" and "known pitfalls".
2. Music: when inputs/ has an audio file -> analyse it with analyze.py and write the chosen section into plan.music (file pointing at the real audio file, section.start_s/end_s).
3. **Required inputs (required_inputs)**: list things only the user can provide and without which the planned effect cannot be made, for example:
   - the reference has lyric subtitles -> { "id": "lyrics", "kind": "lyrics", "label": "Lyrics text", "why": "karaoke subtitles; plain text is enough, the system times it automatically" }
   - the user wants their own character, logo or product photo -> kind image, with a clear label.
   plan.json carries a required_inputs array (empty if none). Until the user provides them the approve button is blocked; the user can provide them or choose to skip.
<<WOW>>
3b. **Design the climax first, then lay out the other shots**: read analysis/peaks.json and write plan.peaks (one per reference climax; a short film may make just 1):
   { "id": "P1", "ref_peak": "P1", "shots": ["S8","S9"], "build_from_s": 21.5, "hold_s": [23.6, 24.0], "hit_s": 24.0, "hold_after_s": 1.5,
     "build": "...", "hit": "the picture on the hit frame (subject, size, composition, colour, density)", "after": "...", "sound": "charge / quiet / impact / where the music lands",
     "techniques": ["every technique the reference used, none missing", "+ what we add"], "emotion": "what the viewer should feel at this moment", "key_frame": "out/check/key_1.jpg" }
   The hit lands on a strong beat or section start of the music (hit_s on the beat). Mark the shots in peaks with "hero": true in shots; their action is written down to the frame level (anticipation, burst, hold).
   The other shots exist to carry the viewer to the climax: a hook within the first 3 seconds, and an ending that returns to the climax's emotion (an echo).
   **Emotional arc**: not only rising energy but a small story (wants something -> meets an obstacle or waits -> gets it at the climax), so the hit means something.
   **Variety**: in STORYBOARD.md list each shot's scene and camera position, compute the share of the film taken by the same scene + camera (<= 40%), and change scene or viewpoint between climaxes.
4. Write plan.json (CONTRACT.md format) and STORYBOARD.md: logline, look, borrowed_from_reference, characters / products, each shot's timing, action, transitions, reads,
   assets and sound effects; shot by shot: ref_shot, ref_what, camera (engine spec; when there is a matching reference shot, duration, amount and easing follow that shot's measured values in fingerprint.json,
   copying ease.bezier directly for cubic-bezier). The animation rhythm follows the reference's cadence (one picture per two beats = each drawing held for two frames). Average shot length, title-card share and dark-tone share stay close to the reference (+-30%).
   **Picture changes must be at least as frequent as the reference's**: the reference's changes = hard cuts + in-shot scene-changing transitions (curtain, smoke, iris..., see the scenes in brackets in the STYLE.md shot table),
   count how many picture changes it has per 10 seconds; the plan's composition/scene changes may not be fewer (more if the user wants it livelier). After writing, run python <<SKILL>>/scripts/fingerprint.py plan-check <<dir>>:
   it compares hard-cut counts; "slower than reference" means add cuts or in-shot scene changes; faster than the reference is fine; the shots it lists as "too short" are only a reminder that the camera move will be squeezed.
5. Characters: for each entry in plan.characters write the look clearly (silhouette, proportions, palette, hairstyle, costume, features) and an id; for a character with a user design write "design": "inputs/<image>",
   and measure the design's proportions into the description (for example: body width:height = 1.9:1, eyes in the upper third, hands extend horizontally from mid-body, 4 short legs).
   <<DESIGN>>
   When the engine uses a "one definition file per character" approach such as vector_rig, fill in "file": "build/assets/cast/<id>.js", and first set up the engine skeleton in build/
   and copy the rig into build/assets/ (character files must run there). **Do not write the character definition files yourself**: next, one agent per character works on them at the same time.
6. Assets: each plan.assets item states purpose, kind, query (search keywords) and status: to_fetch for external ones, drawn_in_code for ones drawn in code, user for ones the user provided.
   **Do not download them yourself**: an assets agent fetches them at the same time. For a narrated film, generate the narration draft first and lay out shot timing with the real length (you do this step yourself).
7. Style-setting frames: not this turn; in plan.style_frames write down the pictures to draw, **starting with each climax's key-frame comparison out/check/key_<n>_vs_ref.jpg**,
   then 2-3 out/check/style_<n>.jpg (which shot, what they should show). You draw them after the characters and assets are ready.
8. open_questions holds only things that truly need the user's decision (at most 4); missing material goes in required_inputs, not only in the questions.""",
        H=header(p), brief=p["brief"], inputs=inputs, WOW=WOW, DESIGN=DESIGN, SKILL=SKILL, dir=p["dir"])


def _pre_cast(p: Vars) -> str:
    c = p["character"]
    design = ""
    if c.get("design"):
        design = fill("""**This character has the user's design image <<design>>**: open it first, measure the proportions and draw from it. <<DESIGN>>
   Write the proportions as constants locked into the definition file (all poses and accessories are computed from one set of proportions and face anchors), and bind accessories to face/head anchors.""",
                      design=c["design"], DESIGN=DESIGN)
    return fill("""<<H>>

## Step: make the definition file for character "<<name>>" (pre-production; other characters and the assets are being made by other agents at the same time)
Description in the plan: <<desc>>
1. Read plan.json (look, the shots and actions this character appears in), STYLE.md, <<SKILL>>/assets/vector_rig/README.md (or the engine's SKILL.md on how characters are made).
2. Write only <<file>>: look, palette, proportions, the expressions and poses this film uses (as named poses that shots call directly later). Do not change the rig itself or other characters' files.
   <<design>>
3. Output one quick check image out/check/cast/pre_<<id>>.jpg (front, 3/4, side, 4+ expressions, the 3 most important poses in this film<<sheetnote>>), open the whole thing once,
   and fix obvious problems on the spot (severed limbs, floating parts, wrong proportions). **This is a pre-production draft; no frame-by-frame zoom needed**: after approval the character gate has an independent reviewer for a full by-eye check, and you will also be the one to fix things.
4. Report: which poses/expressions you made and what is still missing (production will fill it in).""",
                H=header(p, "character design"), name=c.get("name") or c["id"], desc=_j(c), SKILL=SKILL, file=c.get("file"), design=design,
                id=c["id"], sheetnote="; put the user's design image at the far left, same height, side by side" if c.get("design") else "")


def _pre_assets(p: Vars) -> str:
    return fill("""<<H>>

## Step: fetch assets (pre-production; the characters are being made by other agents at the same time)
Obtain every asset in plan.json whose status is to_fetch: first use <<SKILL>>/scripts/fetch_assets.py, search the web if that is not enough. Save them to assets/ and write each one's source, author and license into assets/ASSETS.md.
For sound assets listen to the length after fetching and trim silence at both ends; for images check the resolution is enough. **Do not change plan.json**; write the results to assets/fetched.json:
[ { "id": "A1", "file": "assets/...", "source": "...", "url": "...", "license": "...", "attribution": "...", "status": "fetched|failed", "note": "..." } ]
If nothing suitable is found, set status: failed with the reason and a suggestion (for example drawing it in code instead).""", H=header(p, "assets"), SKILL=SKILL)


def _plan_frames(p: Vars) -> str:
    return fill("""<<H>>
<<ENGINE>>

## Step: merge the pre-production results and draw the style-setting frames
The character agents and the assets agent have finished (results: <<results>>).
1. Merge assets/fetched.json into plan.json's assets (file, source, license, attribution, status); for items that could not be fetched use a substitute and update that item.
2. Look at each character's out/check/cast/pre_*.jpg; where something clearly does not match the plan or looks patched together, edit the character file directly (for a character whose agent did nothing, make it yourself).
3. **Climax key frames (most important)**: for each plan.peaks entry, in build/ use the real characters, assets, lighting and effects to make the burst frame at **final-film quality** and save it as the key_frame (full resolution),
   then make out/check/key_<n>_vs_ref.jpg: the reference's hit frame on the left (extract with ffmpeg from <<REF>>), ours on the right, same height, side by side.
   Open the side-by-side and compare honestly: subject size, image density, lighting, colour impact, emotion. **If ours is clearly weaker keep improving** (add density, add light, enlarge the subject, change the composition); never hand in a key frame weaker than the reference.
   In plan.peaks[].key_frame_note write one self-assessment sentence (where it already wins, where it still loses). The user sees these first when approving the plan.
4. Render the remaining plan.style_frames items as 2-3 out/check/style_*.jpg (with the real characters and assets), compare with the matching reference shots side by side, and hand in only when they reach the bar.
5. Update plan.json (style_frames: key_*_vs_ref.jpg first; assets) and STORYBOARD.md; do not change shot content unless necessary.
<<WOW>>
<<EYE>>""", H=header(p), ENGINE=engine(p), results=_j(p["results"]), REF=REF, WOW=WOW, EYE=eye(p))


def _replan(p: Vars) -> str:
    return fill("""<<H>>

## Step: revise the plan from the user's feedback
The user's feedback:
<<message>>

Edit plan.json and STORYBOARD.md (version +1, changelog); fetch assets and redraw the affected style frames if needed (if the climax changed, redo key_<n>_vs_ref.jpg). Do not start generating. Report item by item how you handled each point; say plainly what cannot be done and give an alternative.
If a change sacrifices the heart of the reference (turning a two-person story into a solo, removing the climax) state that trade-off in your report.
When shot timing changes run python <<SKILL>>/scripts/fingerprint.py plan-check <<dir>> again: do not be slower than the reference (unless the user explicitly asks); picture changes may not be fewer than the reference.""",
                H=header(p), message=p["message"], SKILL=SKILL, dir=p["dir"])


def _setup(p: Vars) -> str:
    b = p["config"]["builders"]
    return fill("""<<H>>
<<ENGINE>>

## Step: production setup (you are the director; next <<b>> production agents build shots in parallel, and each segment gets an independent reviewer as soon as it is done)
0. Reuse what pre-production already made, do not redo it: the build/ skeleton, the character definition files (plan.characters[].file), the assets in assets/, the narration draft.
1. In build/ set up (or complete) the production project skeleton: do the shared things first and lock them (palette, fonts, beat table, shared props, subtitle layer, background);
   fix the whole-film spec at the start and write it into the shared files (this is what the final review sends back most often):
   - Subtitle layer: glyph height >= 5% of frame height, a heavy outline (>= 8 px at 1080p) plus a drop shadow or translucent bar, readable on white/light objects; it must read at a glance when shrunk to 390 px wide.
   - Ending: do not hard-cut to black in the last few frames; if black, use a fade of >= 0.4 s with subtitles fading out too.
   - Texture finishing layer (shared by the whole film, on top): follow the reference's texture with paper grain / noise, vignette, colour grading (one set per section of the colour arc), bloom on hits;
     if the reference has paper grain or hand-drawn jitter you **may not remove it** (that is its texture, not noise).
   - Prepare the custom assets for the hero shots (plan.peaks) up front: custom poses, deformed faces, impact frames, particles, light rays, written into the shared character definition or a shared effects file so production agents just call them.
   - Mix: narration about -16 LUFS; music about 10-14 dB below under narration, but audible in gaps without narration (title cards, comic pauses) (about -24 to -28 dBFS RMS); do not use a heavy sidechain that makes the music vanish; measure the gap level once done.
   - Climax sound: place plan.peaks' sound (quiet or pull-out before the hit, charge-up riser, impact / musical downbeat on hit_s) in the shared mix first.
   Each shot gets its own file (painted-animation: src/scenes/<shot>.js; hyperframes: compositions/<shot>.html); the master file hooks up every shot's reference first,
   so production agents only edit their own shot files and do not collide.
1b. **Write camera and timing as a Motion Score** (docs/COMPILER.md stage 2; shot files no longer hand-write camera moves or hard-coded seconds):
   - python <<SKILL>>/scripts/motion_score.py from-ref <<dir>> -> build/score/ (film.json + shots/<shot>.json): each shot's camera move is **measured and transferred** from the matching reference shot
     (same duration, amount, fitted easing; from_ref records the source).
   - Adjust per the plan: each shot's camera.base (x, y = the world coordinate at frame centre, zoom, rot in radians) and the moves' targets (for example, to push in on the eyes aim base and by at the eyes),
     **keeping the transferred duration and ease** unless the plan deliberately differs; film.json's cues hold the times of climaxes and key actions (for example "P1_hit": "B28"; time syntax in <<SKILL>>/scripts/score/timeexpr.py).
   - python <<SKILL>>/scripts/motion_score.py validate build/score (fix every error); python <<SKILL>>/scripts/motion_score.py predict <<dir>>
     (predicts each shot's camera difference from the reference without rendering; fix majors, or write in production.json's score.notes why the difference is deliberate).
   - After changing composition targets run python <<SKILL>>/scripts/motion_score.py optimize <<dir>> --peaks: without rendering it searches each shot's camera start, duration and easing (composition amounts unchanged)
     to get closer to the reference, and tunes the shots around the climaxes together so the predicted tension at plan.peaks' hits looks more like the reference's burst; check out/check/score_optimize.json's changes,
     and if reasonable run again with --apply to write back to build/score (every change is recorded in "tuned").
   - python <<SKILL>>/scripts/motion_score.py compile build/score --out <where the engine loads it>: canvas engines (painted, pixel...) build/src/score.js, loaded in studio.html before the shot scripts;
     HyperFrames build/assets/score.js, loaded in index.html after kit.js.
   - Add to production.json "score": { "dir": "build/score", "js": "<compile output>", "compile": "<the full compile command>", "notes": "..." }.
2. **Characters**: build every character with the engine's character system (for 2D vector styles always use the skeleton + one-piece silhouette character from <<SKILL>>/assets/vector_rig/, never characters assembled from separate shapes;
   painted styles use the cast_rig character skeleton). **One definition file per character** (for example build/assets/cast/<character id>.js), with the skeleton / rig itself in one separate shared file;
   shots may only call the character definitions and may never draw a character's body parts separately inside a shot. (Each character is reviewed and fixed by a different agent at the same time, so they cannot all live in one file.)
   The shared file provides pose blending (for example blendPose(P0, P1, k)), which interpolates the **drawn** hand/foot positions and angles: when an IK target is out of arm reach, clamp it to where the hand can reach before interpolating.
   (One real production interpolated an unreachable IK target: for the first 80% of the time the hand stayed straight and still, and the whole 0.26 s motion was squeezed into the last frame; review rejected it three times.)
3. **Character sheets**: one out/check/cast/sheet_<character id>.jpg per character (full resolution): front, 3/4, side, 5+ expressions,
   6+ action poses this film uses (raising a hand, waving, holding things, sitting, running, startled...). Plus one out/check/cast/sheet.jpg with all characters side by side (proportions, interaction poses).
   Every sheet needs a command that can regenerate it (written into production.json's characters[].render). Open and check them yourself first.
   When plan.characters is empty (pure title cards, motion graphics, films without characters) skip 2 and 3: make no sheets, write "characters": [] in production.json, and do not add characters yourself.
4. Write build/production.json:
   { "cast_sheet": "out/check/cast/sheet.jpg",
     "characters": [ { "id": "dou", "name": "Dou", "file": "build/assets/cast/dou.js", "sheet": "out/check/cast/sheet_dou.jpg", "render": "command that regenerates this sheet" } ],
     "rig_files": ["build/assets/rig.js"],
     "chunks": [ { "id": "C1", "shots": ["S1","S2","S3"] }, ... ],   <- split the shots into about <<b>> segments by narrative section (fewer segments when there are few shots), 1-4 shots each; keep continuous action and shots with many cross-shot seams in the same segment
     "shot_files": { "S1": "build/src/scenes/S1.js", ... },
     "prerender": { "cwd": "build", "args": ["python", "render.py", "--frames", "--range={start}:{end}", "--workers=2"] },   <- only for cached frame-by-frame engines (render.py --frames); after each segment passes review the system renders that segment's final frames in the background, so at assembly only changed shots need redrawing
     "how_to_preview": "how production agents render stills and strips of their own shots (the command; for HyperFrames projects wrap hf_frames.py, converting in-shot times to film times, outputting sheet / strip / crops in one go)", "how_to_render": "...", "shared_readonly": ["..."] }""",
                H=header(p), ENGINE=engine(p), b=b, SKILL=SKILL, dir=p["dir"])


def _cast_qa(p: Vars) -> str:
    c, rnd = p.get("character"), p["round"]
    only = fill("**This round you review only the character \"<<n>>\"**: look at <<sheet>> (other characters have other reviewers). Fix log is out/check/cast/fixes_<<id>>.json. Write the result to out/check/cast/review_<<id>>.json (same format as below).\n",
                n=c.get("name") or c["id"], sheet=c.get("sheet"), id=c["id"]) if c else ""
    lineup = ("**Every character has already passed on its own; this round you look only at the side-by-side image out/check/cast/sheet.jpg**: consistent proportions and art style across characters, and whether interaction poses (holding hands, standing side by side...) interpenetrate or fail to connect. Do not pick at individual characters' details again.\n"
              if p.get("lineup") else "")
    return fill("""<<H>>

## Step: character gate (round <<round>>), no shot is started until the characters pass
<<only>><<lineup>>
1. Read plan.json's characters and the brief; open every sheet in out/check/cast/ and **zoom in on every character, every expression, every pose**
   (crop full-resolution blocks with Python PIL, save to out/check/cast/qa_*.png, then open them).
2. From round 2: first read out/check/cast/fixes.json and verify, item by item, that last round's problems are really fixed (look at the after screenshots, not at the description).
<<EYE>>
Also judge: does the look match the plan's description, is it distinctive enough while staying within the reference's style, could it be mistaken for a well-known existing character.
   **For characters with a user design image**: put the design next to every pose in the sheet (assemble with PIL into out/check/cast/qa_<id>_vs_design.jpg) and compare one by one;
   proportion drift (taller, narrower), wrong number or position of limbs, accessories covering the body or worn on the wrong part are blockers.
<<BAR>>
3. <<QA>>
   Anything that would make a viewer feel "patched together, cheap, inconsistent" is a blocker.""",
                H=header(p, "character reviewer (independent, did not take part in production)"), round=rnd, only=only, lineup=lineup, EYE=eye(p), BAR=bar(p),
                QA=qa_out("out/check/cast/review.json", '{ "pass": true|false, "issues": [ { "character": "...", "what": "pose/expression/part", "issue": "...", "fix": "..." } ], "verified_fixes": [ { "issue": "...", "fixed": true|false } ], "needs_user": [] }'))


def _cast_fix(p: Vars) -> str:
    c = p.get("character")
    mine = ""
    if c:
        mine = fill("""**You handle only the character "<<n>>"**: you may change only <<file>>, then regenerate <<sheet>> with this character's render command in production.json.
Other characters are being fixed by other agents at the same time, **you may not change the shared skeleton / rig files (<<rig>>) or other characters' files**; when a problem cannot be solved without changing the shared skeleton, write that item with "status": "shared" and the suggested change, and the director handles it centrally.
Write the fix log to out/check/cast/fixes_<<id>>.json (same format as below).
""", n=c.get("name") or c["id"], file=c.get("file"), sheet=c.get("sheet"), rig=", ".join(p.get("rigFiles") or []) or "rig", id=c["id"])
    shared = "**This round handle only the items the character agents reported as needing a shared-skeleton change** (status: shared), then regenerate all sheet_*.jpg and sheet.jpg.\n" if p.get("shared") else ""
    msg = f"\nThe user's instruction after looking at the sheets (follow it first): {p['message']}\n" if p.get("message") else ""
    return fill("""<<H>>
<<ENGINE>>

## Step: fix the characters (character review round <<round>> did not pass)
<<mine>><<shared>>
Issue list:
<<issues>>
<<msg>>Fix the shared character definition item by item (not just one picture) and regenerate out/check/cast/sheet*.jpg.
Write out/check/cast/fixes.json: [ { "issue": "...", "change": "what you changed", "before": "out/check/cast/fix_<n>_before.png", "after": "..._after.png" } ],
each item needs full-resolution before/after crops (same part, same pose); open them yourself to confirm it is really fixed. For things that cannot be done write "status": "cannot" and the reason.""",
                H=header(p), ENGINE=engine(p), round=p["round"], mine=mine, shared=shared, issues=_j(p["issues"], 1), msg=msg)


def _build_chunk(p: Vars) -> str:
    ch = p["chunk"]
    return fill("""<<H>>
<<ENGINE>>

## Step: build shot segment <<cid>>: <<shots>>
First read build/production.json (shared files, shot file locations, preview command), plan.json's specs for these shots, and the character sheets in out/check/cast/.
- Polish items left by the character review (severity polish in out/check/cast/review*.json) that appear in your shots: handle them in passing in the shot file (swap that shot's hand shape, say); do not touch shared files.
- If other segments have already passed review (shots that pass in out/check/shots/*.review.json), open their *_sheet.jpg once: match their line weight, palette, character size, subtitle style and shot rhythm so the whole film looks like one person made it.
- Several production agents render at the same time: preview by rendering only the few frames you need (stills/strip), do not repeatedly render whole stretches, and do not open many parallel workers.
- Edit only your own shot files; shared files (characters, palette, master file) are read-only; when a shared file has a problem write it in the notes of out/check/shots/<<cid>>.done.json and do not change it.
- Always call the shared character definitions; look, proportions and palette must match the sheets; never draw arms, hands or bodies yourself inside a shot.
- **Always take camera moves from the Motion Score** (production.json's score): canvas engines `const c = Score.cam('S3', t); camBegin(c.x, c.y, c.zoom, c.rot)`;
  HyperFrames in draw(t, S): `S.cam.setAttribute('transform', Score.svgCamLocal('S3', t))` (do not use the project Kit's S.camera: some projects' versions ignore roll).
  Do not hand-write lerp camera moves or hard-coded seconds in the shot file: use Score.cue('P1_hit') and Score.beat(n) for key times; for shots at one picture per two beats use Score.held('S3', t) as the character action's time.
  To change a camera move edit your own shot's build/score/shots/<shot>.json (only your own shot; film.json is read-only), then run production.json's score.compile.
- **Hero shots** ("hero": true in plan.shots, part of plan.peaks): follow plan.peaks' build/hit/after down to the frame level; you may use custom poses, exaggerated deformation, impact frames, smears,
  light rays, particles, camera shake (when you need a new character pose or deformed face write "status": "shared" in the notes asking the director to add it to the shared character definition; never stack arms or body on top inside the shot).
  When done use clip_strip.py to put this stretch next to the reference climax (analysis/peaks.json from-to) as out/check/shots/<shot>_peak_vs_ref.jpg, open it and compare: if our hit is less striking than the reference keep adding; do not hand it in.
<<WOW>>
- After finishing each shot render and check it (do not build everything and look at the end): stills (start / middle / end) and **a 12fps consecutive strip for each action**, saved as out/check/shots/<shot>_sheet.jpg,
  and crop every character to full-resolution out/check/shots/<shot>_crop_*.png, then open and look at them yourself.
<<EYE>>
- **As soon as each shot is done and you have checked it, write out/check/shots/<shot>.done.json**: { "id": "S1", "sheet": "...", "crops": ["..."], "notes": "..." },
  then carry on with the next shot. The moment this file is written an independent reviewer starts reviewing that shot (you do not wait); afterwards do not change a handed-in shot except in a fix round.
- When all are done write out/check/shots/<<cid>>.done.json: { "shots": [ { "id": "S1", "sheet": "...", "crops": ["..."], "notes": "..." } ] }""",
                H=header(p, "production"), ENGINE=engine(p), cid=ch["id"], shots=", ".join(ch["shots"]), WOW=WOW, EYE=eye(p))


def _shot_qa(p: Vars) -> str:
    ch = p["chunk"]
    shots = p.get("shots") or ch["shots"]
    strict = "are all blockers" if p.get("quality") == "fine" else "are blockers or polish according to the quality mode above"
    tail = "Fast mode: only the hard defects listed above fail." if p.get("quality") == "fast" else "Be strict: whatever a professional animation director would send back fails."
    return fill("""<<H>>

## Step: review shots <<shots>> (part of segment <<cid>>, round <<round>>)
1. Read plan.json's specs for these shots (action, camera, ref_shot), the character sheets in out/check/cast/, and these shots' <shot>.done.json (or <<cid>>.done.json) in out/check/shots/.
   Other shots of the same segment may still be in production; review only the named shots; when the previous shot is already done also check the seam "previous shot's last frame -> this shot's first frame".
2. **First use the images the production agent already output** (<shot>_sheet.jpg, strips, crops, <shot>_peak_vs_ref.jpg): when they are newer than the shot file look at them directly and do not re-capture (capturing is the slowest thing).
   Capture more with the preview command (build/production.json's how_to_preview; hf_frames for HyperFrames) only when the shot file is newer than those images, they are not enough, or you need to zoom in on one place; capture every needed time in one go.
   Look at consecutive frames at 12fps overall, and at every film frame for 0.25 s around each pose/expression change (capture only that short stretch: render.py --strip=a:b is already per frame,
   hf_frames.py --range a:b:f, clip_strip.py --fps <film fps>). Look only at frames the film really has: hf_frames snaps the time to the frame shown at that moment;
   when computing times yourself use frame number/fps, never a step like 0.0417 (one real run saw a designed in-between pose between frames at 30fps and the film jumped in one frame).
   When a pose changes in one frame, write in the issue which two frames (frame times) and what changed between them so the production agent can check frame by frame.
   The matching reference shot is in analysis/ (sheet_scenes.jpg; use ffmpeg to extract frames from <<REF>> when needed).
3. From round 2: first read out/check/shots/<<cid>>.fixes.json and verify item by item with the after screenshots that each is really fixed; list unfixed ones back as issues.
<<EYE>>
Also: whether action and camera follow the plan and the reference shot's technique; compare look consistency with the character sheets.
   **Motion**: every action needs 12fps consecutive frames (when the production agent's strip is not enough, capture your own with the preview command's strip mode or hf_frames --range). A pose change in one frame, a prop teleporting,
   something that should move but does not, stiff whole-block rotation, an acting shot completely still for over 1 s <<strict>>.
   **Hero shots** (plan.peaks): open <shot>_peak_vs_ref.jpg (or make it yourself with clip_strip.py), reference on top, ours below, compared frame by frame.
   A hit weaker than the reference (small subject, empty frame, no hold, covered by a flash, no anticipation or impact) is a blocker; write exactly where it falls short and what to add.
<<BAR>>
4. <<QA>>
   <<tail>>""",
                H=header(p, "shot reviewer (independent, did not take part in production)"), shots=", ".join(shots), cid=ch["id"], round=p["round"],
                REF=REF, EYE=eye(p), strict=strict, BAR=bar(p), tail=tail,
                QA=qa_out(p.get("out") or f"out/check/shots/{ch['id']}.review.json", '{ "shots": [ { "id": "S1", "pass": true|false, "issues": [ { "time": 1.2, "where": "position in frame", "issue": "...", "fix": "..." } ] } ], "verified_fixes": [ { "issue": "...", "fixed": true|false } ], "needs_user": [] }'))


def _fix_chunk(p: Vars) -> str:
    ch = p["chunk"]
    why = "the must-fix items the final review listed after watching the whole film; these items are in your segment" if p.get("final") else f"review round {p['round']} did not pass"
    msg = f"\nThe user's instruction (follow it first): {p['message']}\n" if p.get("message") else ""
    final = "\nThis is the final review stage: the director re-exports the whole film after you; just fix and render-check your own shot files, do not render the whole film." if p.get("final") else ""
    return fill("""<<H>>
<<ENGINE>>

## Step: fix shot segment <<cid>> (<<why>>)
Shots that did not pass and their issues:
<<bad>>
<<msg>>First look at out/check/shots/<<cid>>.shared.json (if present): shared features the director has already fixed; apply them in the shots following its api.
Fix item by item (edit only your own shot files), then re-render the affected stills/strips and character crops.
Write out/check/shots/<<cid>>.fixes.json: [ { "shot": "S2", "issue": "...", "change": "what you changed", "before": "..._before.png", "after": "..._after.png" } ],
before/after are full-resolution crops of the same second and same position; open them yourself to confirm the fix; for fixes to motion also attach **film-frame-by-frame** consecutive frames for 0.25 s before and after the changed spot (hf_frames.py --range a:b:f; a pose change within one frame shows only frame by frame).
The frame-by-frame range runs from **0.3 s before the changed interval starts to 0.3 s after it ends**: new problems introduced by a fix are almost always at the border between changed and unchanged (one real production looked only at frames after the change, and on the border frame four things changed at once, costing another round).
Shared-file problems you do not fix yourself: write "status": "shared" and say what the director should change.<<final>>""",
                H=header(p, "production"), ENGINE=engine(p), cid=ch["id"], why=why, bad=_j(p["bad"], 1), msg=msg, final=final)


def _shared_fix(p: Vars) -> str:
    ch = p["chunk"]
    return fill("""<<H>>
<<ENGINE>>

## Step: fix shared files (reported by the production agent of segment <<cid>>; these problems can only be fixed by changing shared files)
<<items>>
Other segments are being built in parallel, so:
- Make only "additive" or backward-compatible changes (for example add a new hand shape 'palm' to the rig, never change how an existing hand shape looks); when a change affects shots that already passed, say so in the report.
- After changing, regenerate the affected character sheets with production.json's preview method and render before/after crops of <<cid>>'s related shots, and open them yourself to confirm.
- Write out/check/shots/<<cid>>.shared.json: [ { "issue": "...", "change": "which shared file you changed and what", "api": "how shots call it (for example handR: 'palm')", "after": "...png" } ].
Do not edit <<cid>>'s own shot files; how a shot uses the new feature goes in the api field, and that segment's production agent applies it.
Exception: when the problem is in a shot file of **another segment that already passed review** (for example the previous shot of a cross-segment seam, its last few frames), nobody is editing that file now, so edit it yourself, confirm by re-capturing that shot's affected times with hf_frames, and record it in shared.json.""",
                H=header(p), ENGINE=engine(p), cid=ch["id"], items=_j(p["items"], 1))


def _assemble(p: Vars) -> str:
    return fill("""<<H>>
<<ENGINE>>

## Step: assemble the film (all shot segments have passed review)
1. Read build/production.json and the items with "status": "shared" in each segment's out/check/shots/*.fixes.json, and fix the shared-file problems first.
2. Join all the shots: transitions, music, sound effects, subtitles (lyric subtitles may only use analysis/lyrics/subs.lrc or an LRC in inputs; with none, no lyric subtitles).
3. Final-render out/video.mp4 (render.py --frames is cached: segments that passed review are mostly already rendered in the background, so only changed shots are redrawn; do not delete out/frames); confirm there is an audio track (ffprobe; if not, mux the mix in). Run python <<SKILL>>/scripts/compare.py <<dir>>; check every seam (0.5 s strip before and after).
   Rendering the whole film once takes several minutes: when you see things to adjust, first list them all, fix them, check the changed spots with the capture command (HyperFrames: hf_frames), and **re-render only once after everything is fixed**;
   do not render the whole film after each single change (one real production rendered 4 times at this step and lost 12 minutes).
4. Run python <<SKILL>>/scripts/motion_check.py out/video.mp4 --out out/check/motion: black frames mid-film, a hard cut to black at the end, and unexpected long stillness must be fixed before handing in.
5. For each plan.peaks use clip_strip.py to make out/check/peak_<n>_vs_ref.jpg (ours build_from_s to hit_s+hold_after_s against the reference peaks.json from-to), open and compare; if it clearly loses to the reference, fix it first.
6. Report: length, resolution, one sentence per shot, and the parts that are not perfect yet or are placeholders.""",
                H=header(p), ENGINE=engine(p), SKILL=SKILL, dir=p["dir"])


def _critique(p: Vars) -> str:
    fast = ""
    if p.get("quality") == "fast":
        fast = """
**Quality mode: Fast** (the user chose speed and can upgrade and fix later). Score honestly and write issues honestly, but **must_fix holds only**: hard defects a viewer sees at a glance at normal speed
(a character that does not match its design, body detached or interpenetrating, broken / black / flickering frames, unreadable subtitles, a hero that cannot be found) and climaxes judged ref_better; everything else (including weaknesses you mention in why for an ours_better climax,
and items scoring < 4) goes in nice_to_have, and the user's upgrade of quality will fix them. The rule below "must have a matching must_fix" does not apply in Fast mode.
"""
    return fill("""You are the **independent reviewer** of this film (a senior art director), not its maker; you took no part in production and have no reason to defend it.
Working directory is the workspace root; project folder: <<dir>>. First read the quality bar in <<SKILL>>/SKILL.md and the engine's SKILL.md.
The user's brief: <<brief>>
<<RULES>>

You may only read, measure and look, and write out/check/critique.json and critique.md; do not change other files. Every shot already went through shot review during production (they catch flaws only).
**Your job is to judge whether the film can give people goosebumps and whether it reaches the reference's level**, not to confirm "no errors".
<<WOW>>
<<fast>>

1. The reference: analysis/report.json, peaks.json, the sheet images.
2. **Climax showdown (do this first, most important)**: for each plan.peaks entry use clip_strip.py to make out/check/critic/peak_<n>_vs_ref.jpg
   (ours: build_from_s to hit_s+hold_after_s; reference: peaks.json from-to), open it and compare frame by frame: build-up, breath-hold, the hit frame, hold, image density, subject size, where the sound lands
   (use ffmpeg's astats/ebur128 to measure the loudness change around our hit and compare with the reference). Judge ours_better / equal / ref_better and give concrete reasons.
   **ref_better cannot pass**: in must_fix write what must be added to win (specific to technique, frame count, size).
   **Even when you judge ours_better, each weakness you mention in why (hero too small, breath-hold too long, nothing to look at after the hit, an accessory read wrongly) gets its own must_fix**: the climax is the whole value of this film, so it never goes in nice_to_have.
   In hero shots a pose change in a single frame (no in-between), or the hero under 30% of the frame height on the hit or hold, is a must_fix.
3. The film: extract one frame every 0.5 s with ffmpeg into out/check/critic/ as an overview and open them all; for every seam extract a strip 0.5 s before and after;
   look at each action in 12fps consecutive frames with clip_strip.py (skipped frames, teleporting, things that should move but do not, stiffness); extract full-resolution zooms at suspicious spots.
   Run python <<SKILL>>/scripts/motion_check.py out/video.mp4 --out out/check/critic/motion and open every strip it produces.
4. Run compare.py, look at compare_all.jpg and fingerprint_overlay.png; read the findings in out/check/style_distance.json (measured: camera easing and duration,
   tension curve and climax shape, cuts on beat, cadence, colour). Check every major yourself by extracting frames: if true and visible to a viewer list it as must_fix (write the measured numbers and the suggested
   cubic-bezier / frame count in fix); measurement misjudgments (a UI overlay, a transition read as a camera move) get noted in critique.md. Score shot by shot (CLAUDE.md requires every shot >= 4).
4b. Character design images (plan.characters[].design): for each shot extract one frame where the character is clear, assemble it with the design into one side-by-side image and compare one by one (proportions, eyes, limbs, accessory placement).
4c. Variety: from the 0.5 s overview compute the share of the film held by the same scene + camera position (> 40% is a must_fix); whether any composition is held too long during the build-up before a climax.
5. **In round 1 list every problem a viewer can see in must_fix**, do not save them for later rounds.
   From round 2: first read out/check/fixes.json and **verify item by item that last round's must-fix items are really fixed** (look at its before/after, then extract frames at the same second of the film yourself; fixes to motion must be checked in 12fps consecutive frames, never a single frame);
   anything claimed fixed but not fixed goes back into must_fix as is with the note "listed last round, still not fixed". **Re-watch every modified shot whole at 12fps**, and list new problems the modification introduced in must_fix.
   From round 2 new must_fix items may only be: items not fixed, new problems caused by a fix, or true blockers (a viewer sees them at a glance); the rest go in nice_to_have, do not add more every round.
   **nice_to_have may hold only things a viewer cannot see at normal speed.** A broken character silhouette (notches, missing corners, diagonal cuts, hands/feet not connected to the body), outline-less fragments,
   a wrongly read accessory: whenever visible in the film at ordinary size they are must_fix, in whichever round they are found.
<<EYE>>
6. Write out/check/critique.json:
   { "pass": false,
     "peaks": [ { "id": "P1", "ours": [21.5, 25.5], "ref": [24.0, 29.0], "ref_file": "analysis/proxy.mp4", "strip": "out/check/critic/peak_1_vs_ref.jpg", "verdict": "ours_better|equal|ref_better", "why": "specific" } ],
     "scores": { "climax impact":1-5, "opening hook":1-5, "picture quality":1-5, "character fidelity":1-5, "character acting":1-5, "variety":1-5, "motion flow":1-5, "camera":1-5, "composition density":1-5, "flaws":1-5, "subtitles and titles":1-5, "rhythm and continuity":1-5, "sound":1-5 },
     "score_notes": { "climax impact": "evidence for this score (second + what you saw)", "...": "..." },
     "shots": [ { "id": "S1", "score": 1-5, "why": "one sentence" } ],
     "must_fix": [ { "shot": "S6", "time": 12.3, "issue": "specific problem", "fix": "specific change" } ],
     "needs_user": [ { "kind": "lyrics|audio|image|text|other", "issue": "what is missing (for example: no lyrics text, so karaoke subtitles are impossible)" } ],
     "verified_fixes": [ { "issue": "...", "fixed": true|false } ],
     "nice_to_have": [], "summary": "one sentence" }
   **Scores use the reference as the yardstick**: 5 = better than the reference; 4 = the same level as the reference (put side by side you cannot tell which is the cheaper one); 3 = visibly cheaper than the reference; 2 = clearly a step below; 1 = broken.
   Every item needs evidence in score_notes; you may not give one score all the way down the row; a 4 means you would show it next to the reference.
   Rules: must_fix holds only things the director can fix; missing user material always goes in needs_user, never must_fix (and costs no points);
   any item < 4, any shot < 4, any climax ref_better must have a matching must_fix; pass may be true only when there is no must_fix.
Finish with a 3-5 line report of the conclusion.""",
                dir=p["dir"], SKILL=SKILL, brief=p["brief"], RULES=RULES, WOW=WOW, fast=fast, EYE=eye(p))


def _revise(p: Vars) -> str:
    title = "(user feedback)" if p["round"] == "user" else f"(must-fix from final review round {p['round']})"
    bf = p.get("builderFixes") or []
    builder = ""
    if bf:
        builder = fill("""
The segments' production agents have already fixed the must-fix items in their own segments (<<files>>, each with before/after): do not redo those shots,
render them in when you re-export the film, and merge their fixes item by item into out/check/fixes.json (copy before/after from their files; items with status shared are yours to handle).
""", files=", ".join(bf))
    return fill("""<<H>>
<<ENGINE>>

## Step: revise the film <<title>>
<<message>>
<<builder>>
Fix item by item (touch only the related shots; a change to a shared file requires checking every shot that uses it); for each item first look at the changed spot with the capture command, and after all are fixed re-export out/video.mp4 once (a whole-film render takes several minutes), and update plan.json at the same time (version +1, changelog).
- Always change a character's motion through pose parameters (arm angle, hand shape, expression) or the shared character definition; **never stack arms, hands or bodies separately inside a shot** (this creates shoulder seams and outlines running into the clothes).
  When a character needs a move the rig cannot do, add a pose or hand shape to the shared character definition and regenerate the sheets to confirm.
- After changing, use hf_frames to capture full-resolution frames 0.5 s before and after the changed spot, look over them with the by-eye checklist, and only then hand in; fixes to motion attach **film-frame-by-frame** consecutive frames (clip_strip.py --fps <film fps> or hf_frames.py --range a:b:f),
  not a single frame and not 12fps: a pose change or teleport within one frame shows only frame by frame (this is exactly how the reviewer caught it).
  The frame-by-frame range runs from 0.3 s before the changed interval starts to 0.3 s after it ends: new problems introduced by a fix are almost always at the border between changed and unchanged.
- When a fix touches a climax (plan.peaks), redo the clip_strip.py side-by-side against the reference and confirm our hit does not lose to the reference.
- After changing re-run motion_check.py out/video.mp4 --out out/check/motion and confirm no new black frames or hard cuts to black.
- When re-exporting the film use the engine's cache (render.py --frames re-renders only the changed shots); never delete the whole film and re-render from scratch.
- When you touch a character (flip, accessory, pose) re-watch the whole shot at 12fps and confirm accessories turn with the body and nothing new broke.
<<EYE>>
**Every item needs evidence**; write out/check/fixes.json:
[ { "issue": "...", "shot": "S6", "time": 12.3, "change": "what you changed", "before": "out/check/fixes/<n>_before.png", "after": "..._after.png", "status": "fixed|cannot" } ]
before is a frame at the same second from the film before the change, after from the new film (full-resolution crop at the problem spot); open them yourself to confirm it is really fixed; for things that cannot be done write cannot and the reason.
The next review checks item by item; claiming fixed when it is not will be sent back as is.""",
                H=header(p), ENGINE=engine(p), title=title, message=p.get("message") or "(No film-wide must-fix items this round.)", builder=builder, EYE=eye(p))


FIX_FORMAT = fill("""## Fix the file format
Project folder: <<dir>>. The files you just wrote do not follow <<SKILL>>/CONTRACT.md and the server cannot read them:
<<bad>>
Rewrite just these files in the CONTRACT.md format (keep your judgement as it was, fix only the format) and do nothing else.""", SKILL=SKILL)


def fix_format(dir_: str, bad: list[str]) -> str:
    return fill(FIX_FORMAT, dir=dir_, bad="\n".join(f"- {b}" for b in bad))


PROMPTS: dict[str, Callable[[Vars], str]] = {
    "style": _style, "plan": _plan, "pre_cast": _pre_cast, "pre_assets": _pre_assets, "plan_frames": _plan_frames,
    "replan": _replan, "setup": _setup, "cast_qa": _cast_qa, "cast_fix": _cast_fix, "build_chunk": _build_chunk,
    "shot_qa": _shot_qa, "fix_chunk": _fix_chunk, "shared_fix": _shared_fix, "assemble": _assemble,
    "critique": _critique, "revise": _revise,
}
PHASES = tuple(PROMPTS)
