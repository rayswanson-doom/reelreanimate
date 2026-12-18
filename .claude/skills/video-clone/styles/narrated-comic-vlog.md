---
name: narrated-comic-vlog
engine: hyperframes
medium: 2d-vector
priority: 75
---
# Narrated comic vlog (first-person narration + one chibi comic panel per sentence, telling your own story in a funny way)

## Recognition features
- Visuals: flat vector comics, thick outlines, solid flat colour fills, big-head small-body chibi characters; emotional peaks cut to exaggerated, deliberately ugly big close-ups
- Editing: one narration sentence ≈ one image ≈ one shot, 2–3 seconds on average, with cuts following the narration, not the music beat
- Sound: mainly first-person narration, with background music + cartoon sound effects
- Text: burned-in subtitles throughout (the narration sentence by sentence), chapter title cards, big-number text (amounts, counts)
- Structure: a fast-cut teaser opening → chapter title cards → small loops of "get hooked → thrill → get burned → self-mockery" → callback to the opening, ask the audience a question

## Production defaults
- engine: hyperframes; **characters always use `../assets/vector_rig/` (skeleton + single unified outline)**, with one definition per character in a shared file, and shots supply only pose parameters.
  It is forbidden to assemble the head, body, arms and hands separately from circles and rectangles inside a shot.
- The character setup sheet (front view, 8+ expressions, 6+ poses used in this video) passes the character gate before any shots are made.
- For close-up shots, enlarge the same character with `scale` (the line width thickens with it); do not draw a separate "close-up version" of the head.
- Ugly big close-ups: use an exaggerated expression (scream / cry / evil…) + enlargement + a speed-line background; it is still the same character.
- Narration: a recording supplied by the user is best; otherwise use TTS (media-use), with subtitles aligned to the narration sentence by sentence.
- 1920×1080, 30 fps, length per the request (default 60 seconds).

## Known pitfalls
- A spliced-together look to the characters (floating hands, no neck, double outlines at joints) → this is exactly what happens when vector_rig is not used.
- `<svg>` in HTML defaults to overflow:hidden: edges get clipped when the camera pulls back or pans → set overflow:visible on the svg the character lives in.
- vector_rig's 3/4 side view (turn > 0.5) is currently weak; mainly use the front view and small-angle side views.
