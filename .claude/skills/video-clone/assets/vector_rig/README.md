# vector_rig: unspliced 2D vector characters

**Every 2D vector style (HTML/SVG engines such as hyperframes) must build its characters with this rig.** Do not assemble a character from "one image for the head + one image for the body + rectangular arms".

## Why
Spliced characters end up with: floating hands, arms stuck stiffly to the side of the body, no neck, different proportions in every shot, and double outlines at the joints.
This rig works as follows:
- **Skeleton**: the neck, shoulders, elbows, wrists, hips and knees are real joints; the arms and legs are tapered capsules grown along the skeleton, with the hands and shoes fixed at the ends → always attached.
- **One outer outline**: each depth layer (back-side limbs / body + head / front-side limbs) is only filled with colour, not stroked; an SVG filter then strokes the whole layer's silhouette **once**
  → overlaps merge naturally into one shape with no seams; a front arm over the body still gets a correct occlusion line. Line width scales with the character (lines get thicker in close-ups).
- **One character definition**: each shot only supplies pose parameters, so the look, proportions and colours are always consistent.

## Usage (HyperFrames / any HTML)
```html
<script src="assets/rig.js"></script>
<svg id="stage" width="1920" height="1080" viewBox="0 0 1920 1080"></svg>
<script>
  const hero = VRig.make(document.getElementById('stage'), VRig.presets.chestnut({ scale: 1.2, shirt: '#E9B43A' }));
  const st = { arm: 20 };
  const draw = () => hero.pose({ x: 960, y: 900, expr: 'happy', armR: [st.arm, -25], handR: 'wave' });
  const tl = gsap.timeline({ paused: true, onUpdate: draw });   // HyperFrames seeks the timeline; onUpdate redraws
  tl.to(st, { arm: 150, duration: 0.4, ease: 'back.out(1.6)' }, 0.1);
  draw(); window.__timelines['main'] = tl;
</script>
```
Every frame is redrawn by `pose()` from its parameters (a pure function), so jumping to any frame renders the same result.

## pose parameters
| Parameter | Description |
|---|---|
| `x, y` | Ground point between the two feet (frame coordinates) |
| `scale` | Size (medium shot ≈ 1, close-up 2–3) |
| `facing` | 1 = facing right, -1 = facing left |
| `turn` | 0 front view … 0.8 close to a 3/4 side view (**the 3/4 side view is currently weak; mostly use 0–0.4**) |
| `lean`, `squash` | Body tilt (degrees), squash / stretch (-0.1…0.1) |
| `head`, `headY` | Head tilt (degrees), vertical bob |
| `armL/armR: [shoulder, elbow]` | Angles (degrees); 0 = hanging naturally, 90 = raised sideways, 150–170 = raised high; a negative elbow angle bends upward |
| `legL/legR: [hip, knee]` | Positive = spread apart; for running use opposite values front and back |
| `handL/handR` | `fist`、`open`、`wave`、`point` |
| `expr` | `neutral happy grin smug shock scream cry sad angry deadpan love evil`, or a custom object `{eyes, mouth, brows, blush, tears, sweat}` |
| `blush`, `sweat` | 0–1 overlay |
| `prop` | `{ hand: 'R', draw(g, hand, s) }` draws something held in the hand (phone, cup…) in the hand's coordinate system; it moves with the hand |

Common poses: wave `armR:[150,-25], handR:'wave'` · startled, both hands up `armL/armR:[160,-15], handL/R:'open', expr:'scream'` ·
point `armR:[90,0], handR:'point'` · looking at a phone `armR:[20,-110], prop: phone` · hands on hips `armL/armR:[35,-120]`

## Making a new character
`VRig.presets` holds the look templates (`chestnut`: chestnut-shaped pot-lid bowl cut + hoodie T-shirt, `sprout`: buzz cut + little sprout + glasses). For a new character use
`VRig.make(svg, { ...VRig.DEFAULT, hair: (r, cy, turn) => '<svg path>', hairColor, skin, shirt, pants, shoe, headR, torsoH, … })`，
The hairstyle is written as a single path in head coordinates (centre 0,cy, radius r). Proportion parameters: `headR torsoH shoulderW hipW legLen armLen armR legR handR neckLen`.
All looks are original; when the user supplies their own character design sheet, fill in the hairstyle, colours and proportions from that sheet.

## Verification
`_smoke/rig/` (the setup sheet, close-ups, and a comparison against the old spliced version) and `_smoke/rigHF/` (the wave → startled animation actually rendered by HyperFrames).
