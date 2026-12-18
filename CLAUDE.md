# ReelReanimate

Python 3.12 rebuild of [edenfunf/reelmimic](https://github.com/edenfunf/reelmimic): give it a reference video and a brief; AI agents (the `claude` / `codex` CLIs) analyse the style, plan, build and review a new 2D animation, rendered on CPU with headless Chrome/Edge + ffmpeg. Ships as a standalone Windows exe (PyInstaller). **No Node.js at runtime.**

## Layout
- `launcher.py` exe entry: starts FastAPI on 127.0.0.1:4318, opens the browser; `--py script.py` runs a script with the exe's interpreter (agents use the `reelpy` shim).
- `src/app.py` REST + SSE API. `src/jobs.py` user actions + project snapshot. `src/store.py` job.json, event bus, config.
- Stage machine: `preprod.py` (analyze, style, plan) -> `production.py` (+`cast.py`, `prerender.py`) -> `final.py` (critique/revise). `turn.py` runs one agent turn (slot budget, contract check, retry); `agents.py` spawns/parses the CLIs; `review.py` the review->fix loop; `contract.py` validates agent-written JSON; `prompts.py` all agent prompts (English).
- `src/cdp.py` stdlib raw-CDP browser driver; `src/render.py` frame renderer/encoder (CLI: `python -m src.render --project=DIR ...`); `src/engine_setup.py` scaffolds engine projects.
- `src/runtime_bootstrap.py` finds/downloads ffmpeg, ffprobe, yt-dlp, checks browser + claude CLI (`/api/doctor`).
- `.claude/skills/` video-clone (router, analysis, scoring), hyperframes, and the 2D engines (painted-animation, crayon-storybook, pixel-art, paper-cutout, whiteboard, anime-cel). `web/` React source (built to `web/dist` in CI). `shared/types.ts` shared TS types.

## Rules
- CPU only: defaults `BUILDERS=2`, `MAX_AGENTS=4`, ffmpeg `libx264 -preset fast -crf 20`.
- Agents write only the files in `.claude/skills/video-clone/CONTRACT.md`; the server decides stage changes. Never edit `job.json` by hand.
- `/files/<id>/*` must stay confined to the project dir.
- Windows first: no shell-only features, quote paths, use `python_cmd()` for child Python, never hardcode `python3`.
- Licences: MIT core, Apache-2.0 HyperFrames, OFL fonts. Keep `LICENSE`, `LICENSES/`, `THIRD_PARTY_NOTICES.md` in sync.
- No Unity or Expo dependencies. Plugins/MCP servers (see `docs/PLUGINS.md`) are development-time only.

## Commands
- Tests: `python -m pytest tests -q` and `cd .claude/skills/video-clone/scripts && python -m pytest -q`
- Run: `python launcher.py` (needs `pip install -r requirements.txt`; UI needs `web/dist`, build with `cd web && npm ci && npm run build` on a dev machine/CI).
- Slash commands in `.claude/commands/`: /analyze /evaluate /workflow /automate /code /debug /optimize /refactor /test /review /convert /documentation /integrate /memory /export /publish.
