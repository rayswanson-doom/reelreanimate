---
description: Analyze a reference video or a project's current state
argument-hint: "[project-id | path-to-video]"
---

Run the reference analysis (no agents needed): `python .claude/skills/video-clone/scripts/analyze.py <video> --out <dir>` for a new video, or read `projects/<id>/analysis/report.json`, `STYLE.md` and `route.json` for an existing project. Summarise pacing, palette, cuts per minute, audio/BPM, and which engine the router picked and why. Do not edit files.
