---
description: Score a finished video against its reference (style distance + critique)
argument-hint: "<project-id>"
---

Read `projects/$ARGUMENTS/out/check/style_distance.json` and `critique.json`. If missing, run `cd .claude/skills/video-clone/scripts && python -m perception.cli --help` to see the distance command, and run it on `out/video.mp4` vs the reference. Report overall/style/structure scores, the worst components, and the must-fix list. Recommend whether to run /optimize.
