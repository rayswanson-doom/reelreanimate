<div align="center">

# painted-animation

<a href="README.md"><img src="https://img.shields.io/badge/English-2B2233?style=for-the-badge" alt="English"></a>

A Claude Code skill for producing hand-painted animation and lyric videos with Claude Opus 5.5.

</div>

## Overview

The skill enables Claude Opus 5.5 to produce complete animated videos, including storyboarding, character animation, camera work, transitions, music synchronisation and karaoke subtitles. All imagery is drawn procedurally in code; no image generation model is involved.

The method is derived from two projects by John Heibel: [PDoomVideo](https://github.com/JohnHeibel/PDoomVideo), a 156-second music video produced largely autonomously by Opus 5.5, and [ClaudeAnimationBase](https://github.com/JohnHeibel/ClaudeAnimationBase), a general-purpose animation kit based on it. This skill packages both into a single workflow and extends it with a lyric-video pipeline that covers tempo detection, audio clipping and karaoke subtitles.

## How It Works

1. **Storyboard.** Claude writes a shot list covering setting, palette, character arc and transitions. For each shot it lists the "reads", the timed sequence of what the viewer must understand.
2. **Drawing.** Each shot is a JavaScript function that paints the complete frame with p5.js and the [p5.brush](https://github.com/acamposuribe/p5.brush) watercolour library. Every frame is a pure function of time.
3. **Review.** Contact sheets, frame strips and close-up crops are rendered in headless Chrome. Claude inspects the images and revises the code until each shot meets the guidelines.
4. **Output.** Frames are rendered in parallel and encoded to MP4 with ffmpeg, with audio muxed in if provided.

## Characteristics

- **Character consistency.** Each character is defined by a single drawing function, so its design is identical across all shots.
- **Frame-accurate timing.** Because frames are computed from time, events can be aligned precisely to beats or to individual sung syllables.
- **Localised revision.** A change to one element requires editing only the relevant code and re-rendering the affected range; the rest of the video is unaffected.
- **Built-in animation principles.** The engine provides anticipation, squash and stretch, follow-through and acted expression changes as reusable functions.
- **Automated self-review.** Rendered frames are checked against an explicit list covering legibility, timing, contacts, transitions and colour.

## Requirements

- Claude Code with Claude Opus 5.5
- Google Chrome or Edge, ffmpeg (no Node.js)
- Python 3 with numpy (for tempo detection only)

## Installation

```bash
git clone https://github.com/tuzhechen2005/painted-animation ~/.claude/skills/painted-animation
```

## Usage

Describe the desired video in Claude Code, for example:

> Make a 15-second video of Clawd trying to catch a butterfly.

> Make a lyric video for this song. (with the audio file and an LRC file attached)

The skill can also be invoked directly with `/painted-animation`. It creates a project, presents a storyboard, builds and reviews each shot, and writes the result to `out/video.mp4`. Render times depend on the GPU; watercolour fills are considerably slower on integrated graphics.

## Repository Structure

| Path | Description |
|---|---|
| `SKILL.md` | Workflow and rules followed by Claude |
| `template/` | Animation engine: character, brushes, camera, transitions, karaoke, renderer |
| `scripts/new_project.py` | Project scaffolding and toolchain check |
| `scripts/beat_grid.py` | Tempo and beat-phase detection with LRC line alignment |
| `references/music-video.md` | Guidelines for music videos and longer productions |

## Acknowledgements

The animation engine and guide are adapted from [ClaudeAnimationBase](https://github.com/JohnHeibel/ClaudeAnimationBase) by John Heibel (MIT License; see [template/LICENSE](template/LICENSE)). The overall method follows his [PDoomVideo](https://github.com/JohnHeibel/PDoomVideo). The project uses p5.js, p5.brush, Puppeteer and ffmpeg. The skill and the example were produced with Claude Opus 5.5 in Claude Code.

## License

MIT
