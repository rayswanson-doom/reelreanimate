---
description: Refactor a module without changing behaviour
argument-hint: "<module>"
---

Refactor `$ARGUMENTS`: first run `python -m pytest tests -q` to get a green baseline, make small behaviour-preserving steps, rerun after each, and stop if anything changes. Do not touch prompts' wording unless asked.
