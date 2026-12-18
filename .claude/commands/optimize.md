---
description: Speed up rendering or cut agent usage on CPU-only machines
argument-hint: "[area]"
---

Profile before changing: frame cache hit rate (`build/frames/manifest`), render workers (`DEFAULT_WORKERS`), ffmpeg settings (`libx264 -preset fast -crf 20`), screenshot size/format, agent rounds (quality preset). Propose measured changes only; keep defaults BUILDERS=2, MAX_AGENTS=4.
