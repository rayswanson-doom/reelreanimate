---
description: Diagnose a failing job, render or test
argument-hint: "<error | project-id>"
---

Reproduce first: for a job read `projects/<id>/job.json` (error, failed) and `events.jsonl`; for a render run `python render.py --sheet=...` in the project; for code run the failing test. Find the root cause before changing anything, fix it, add a regression test, and say what you verified.
