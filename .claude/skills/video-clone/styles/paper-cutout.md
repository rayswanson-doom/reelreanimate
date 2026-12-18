---
name: paper-cutout
engine: paper-cutout
medium: 2d-paper
priority: 70
---
# Paper cut-out / stop-motion (handmade paper look)

## How to recognise it
- Picture: paper fibres visible, irregular cut edges, a drop shadow under every layer, characters are jointed paper puppets (brass pins show)
- Motion: the stop-motion stutter (8–12 poses per second), positions jitter slightly frame to frame
- Transitions: paper slides in, card flips, paper tears, pop-up-book unfolds
- Typical subjects: childlike stories, handmade-style ads, warm short films

## Production defaults
- 1920×1080, 24 fps; character motion uses onStep to keep the stop-motion stutter, the camera can be smooth
- Characters are always original; start from the engine's cast.js (paper-puppet joints) and rework the design
- Subtitles are made as cut-paper letters or paper labels, and must read on a phone
- All API and drawing rules follow `.claude/skills/paper-cutout/SKILL.md` and `GUIDE.md`

## Known pitfalls
- The girl character lulu has a small face: put emotional beats in medium shots or close-ups, use wide shots only for action
- pom has short arms; a raised hand only reaches beside the head -> for high objects, shoot from the side or have pom jump
- There are no side or back views: a turn is a swap of drawings; expressions switch instantly (hide it with a blink); no lip-sync mouth shapes
- Pale tissue over dark paper turns dirty: do not cover important colour blocks with tissue
- Animating a shape's size makes the cut edge flicker -> use sx/sy, popUp or a camera zoom instead
- A shot followed by a snapshot-style transition (trBook/trTear/trFlip) must not draw its own exit transition, and must be drawable past its end time
- (Add each new pitfall learned in later productions here.)
