---
name: crayon-storybook
engine: crayon-storybook
medium: 2d-crayon
priority: 70
---
# Crayon / coloured-pencil picture-book style (warm children's-book feel)

## Recognition features
- Visuals: crayon or coloured-pencil strokes, visible paper texture (crayon breaks up over the paper grain), soft pastel colours, slightly childlike lines
- Composition: like a picture-book spread, lots of white space, often a page border or vignette
- Transitions: page turns, fades
- Common subjects: fairy tales, parent-child, warm stories, bedtime stories; often with narration

## Production defaults
- 1920×1080, 24 fps; the line art boils slowly (like redrawn hand-drawn animation)
- Characters are always original; start from the engine's cast.js and adjust the look
- Captions use a picture-book font, and must stay legible on a phone
- For all API and drawing rules, `.claude/skills/crayon-storybook/SKILL.md` and `GUIDE.md` are authoritative

## Known pitfalls
- Characters in wide shots are too small to read the expression → use medium shots or closer for emotional beats, with u at least 30
- Rendering is slow (about 150–400 ms/frame, longer on the page-turn frames); rendering a whole 30-second video alone takes 15–30 minutes; run long renders in sections in the foreground, per the rules
- Lulu's arms are short, so a raised hand only reaches ear height → measure the hand position first before placing props held up high
- Kuri the hedgehog's 3/4 and side views are stiffer than the front, so prefer the front view for acting shots
- It uses a patched p5.brush (to avoid muddy colour build-up); it is generated automatically when the project is scaffolded, and a warning means the p5.brush version changed
- (Add each new pitfall learned in later productions here)
