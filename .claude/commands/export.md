---
description: Export a finished project
argument-hint: "<project-id> [--zip]"
---

Collect `projects/<id>/out/video.mp4`, `plan.json`, `STORYBOARD.md` and `analysis/STYLE.md`. With --zip create `exports/<id>.zip`. Verify the mp4 with `ffprobe` (duration, codec libx264, resolution) and report the path.
