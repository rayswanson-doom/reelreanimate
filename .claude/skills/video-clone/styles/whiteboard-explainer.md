---
name: whiteboard-explainer
engine: whiteboard
medium: 2d-lineart
priority: 70
---
# Whiteboard hand-drawn explainer (draws while it explains)

## How to recognise it
- Picture: white board or paper background, marker lines drawn stroke by stroke, often a hand holding the pen that follows the drawing
- Content: explanations, tutorials, concepts; lots of arrows, circles, icons and handwritten text
- Camera: pans/zooms across one big board to the next topic, or an eraser wipe changes the page
- Sound: usually narration over light background music

## Production defaults
- 1920×1080, 24 fps; the narration pace decides how fast each part is drawn (one narration sentence = one key point drawn)
- Handwriting and key words must be large and readable on a phone; each screen makes one point
- Characters (if any) are always original; start from the engine's cast.js
- All API and drawing rules follow `.claude/skills/whiteboard/SKILL.md` and `GUIDE.md`

## Known pitfalls
- The hand always enters and leaves from the bottom right: lay key content out from top-left to the middle so the hand does not cover it
- Handwriting is revealed diagonally, not in real stroke order; keep subtitle lines short (especially CJK)
- Characters are simple doodles with only 3 views; act by "drawing it + a simple pose", do not plan complex blocking
- Text that is not in the scene but will be used in subtitles must be added to `window.WB_TEXT` so the font preloads
- (Add each new pitfall learned in later productions here.)
