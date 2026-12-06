# Source Audit: edenfunf/reelmimic

- Upstream: https://github.com/edenfunf/reelmimic (branch `main`)
- Audited commit: `0c3bfa108fbd1eb096756d7e863c85240aec08fa` (Merge PR #142, 2026-11-21)
- Tracked files: 1,239
- Audit date: 2026-12-06
- Target: https://github.com/rayswanson-doom/reelreanimate

## 1. Inventory vs. the mission brief

### 1.1 Python analysis scripts (`.claude/skills/video-clone/scripts/`)

| Brief says | Reality | Port effort |
|---|---|---|
| `analyze.py` | 412 lines. Uses ffmpeg, OpenCV, `scenedetect`, optional `yt-dlp`. | Low. Already Python. |
| `fingerprint.py` | **16-line shim.** Real code is `perception/` (10 modules, ~1,700 lines: camera, curves, distance, fingerprint, look, plot, rhythm, tension, video, cli). | Low. Copy the package. |
| `motion_score.py` | **18-line shim.** Real code is `score/` (7 modules, ~1,000 lines) and `optimize/` (4 modules, ~590 lines). | Low. Copy both packages. |
| `compare.py` | 83 lines. | Low. |
| `hf_frames.py` | 232 lines. **Shells out to `npx hyperframes@0.8.80 snapshot`**, which needs Node. | **High.** See 2.1. |
| `fetch_assets.py` | 87 lines. | Low. |
| `align_lyrics.py` | 119 lines. Needs `faster-whisper` (optional). | Low. |
| `timeline.py` | 106 lines. | Low. |
| not in brief | `clip_strip.py`, `motion_check.py`, `yating_tts.py`, `tests/` (8 test files) | Port tests too. |

Python total is about 4,500 lines including tests. About 3,100 lines are in the `perception/`, `score/` and `optimize/` packages.

### 1.2 Server (`app/server/`, TypeScript, 3,381 lines including tests)

Brief lists: `preprod, production, prerender, cast, final, review, turn, jobs, runner, contract, prompts, agents/index`.
Also present and needed: `index.ts` (Express routes), `store.ts`, `env.ts`, `inputs.ts`, `types.ts`, `agents-cache.ts`, plus 11 `*.test.ts` files (~1,200 lines) that define expected behavior.

`prompts.ts` (447 lines) is written largely in **Traditional Chinese**. It needs a decision: keep as-is, translate, or make bilingual.

Routes beyond the brief: `/lyrics`, `/inputs`, `/waive`, `/unwaive`, `/resume`, `/accept`, `/retry`, `/cancel`, `/settings`.

### 1.3 Web UI (`app/web/`)

React 18 + Vite + TypeScript: `App.tsx`, `Chat.tsx`, `Project.tsx`, `ui.tsx`, `api.ts`, `i18n.ts`, `types.ts`, `styles.css`. It is not plain HTML/JS, so it needs a build step.

### 1.4 Skills / 2D engines (`.claude/skills/`)

37 skill folders. The 2D engines named in the brief (`painted-animation`, `crayon-storybook`, `pixel-art`, `paper-cutout`, `whiteboard`, `anime-cel`) all exist, plus `motion-graphics`, `hyperframes*` (9 folders) and many others (`music-to-video`, `media-use`, `pr-to-video`, ...). Style files are in `video-clone/styles/` (12 styles + `_disabled/`).

Also not in the brief: `.claude/harness/` (hooks, lib, tests) and `docs/COMPILER.md`, `docs/HARNESS.md`.

## 2. Risks that affect the "no Node.js" requirement

### 2.1 The rendering engines are Node programs
- Every 2D engine renders through `render.mjs`, which imports `puppeteer-core` and drives Chrome.
- `hf_frames.py` calls the `hyperframes` npm CLI (`npx hyperframes@0.8.80`).
- Engine runtime code (`cast_rig.js`, `vector_rig/rig.js`, `src/*.js`) is browser JavaScript. It runs inside Chrome and does **not** need Node. It can be reused unchanged.
- So the work is a Python replacement for `render.mjs` (launch Chrome, step the page timeline, capture frames, pipe to ffmpeg) and for `hyperframes snapshot/render`. That is a real re-implementation, not a transliteration.

### 2.2 The pipeline is driven by an external agent CLI
`agents/index.ts` spawns the `claude` or `codex` CLI, passes prompts through stdin, and the agents write the project files. The Python port can orchestrate this, but "building" shots still depends on a logged-in agent CLI or an API key.

### 2.3 Build-time vs run-time Node
The React UI can be compiled once with Node on a developer machine or CI and shipped as static files. The end user then needs no Node. This is the proposed approach unless the UI is rewritten.

## 3. Packaging risks (Windows `.exe`)

- PyInstaller does not cross-compile. A real `ReelReanimate.exe` must be built on Windows, for example a GitHub Actions `windows-latest` runner on Python 3.12.
- The brief's dependency list omits packages the upstream scripts import: `scenedetect`, `librosa` (and its `numba` dependency), and optional `faster-whisper`. Upstream also lists `opencc-python-reimplemented`.
- `cma` is listed in the brief, but upstream `optimize/cmaes.py` is a self-written implementation (102 lines). Using the `cma` package may not be needed.
- `--onefile` with OpenCV + SciPy + librosa/numba will be large (hundreds of MB) and slow to start, because it unpacks on each launch. `--onedir` plus an installer is more practical.
- Chrome or Edge cannot be bundled. It is detected at runtime, as the brief describes.

## 4. Licensing

| Component | License | Obligation |
|---|---|---|
| reelmimic core (`app/`, `video-clone/`, several engines) | MIT | Keep copyright notice. |
| `hyperframes*`, `media-use`, `motion-graphics`, `music-to-video`, others | Apache-2.0, © HeyGen | Keep license and NOTICE; mark changes. |
| `painted-animation`, `render.mjs` files | MIT (Tu Zhechen, John Heibel) | Keep `LICENSE` files. |
| Fonts | SIL OFL 1.1 | Keep with fonts. |
| Remotion skills, Pixabay SFX | Not bundled upstream | Do not copy. |

`THIRD_PARTY_NOTICES.md` and `LICENSES/` must be carried over.

## 5. Proposed porting plan

1. Copy `perception/`, `score/`, `optimize/`, `analyze.py`, `compare.py`, `fetch_assets.py`, `align_lyrics.py`, `timeline.py`, their tests, and the style Markdown files. Run the tests on Python 3.12.
2. Port the server to FastAPI using the TS tests as the spec: `types`, `store`, `contract`, `jobs` state machine, `runner`, `agents`, then `preprod/production/review/final/turn/cast/prerender`, then routes and SSE.
3. Build `src/runtime_bootstrap.py` (ffmpeg, ffprobe, yt-dlp, Chrome/Edge, agent CLI checks, `/api/doctor`).
4. Replace `render.mjs` and `hyperframes snapshot` with a Python Chrome driver (CDP), reusing the in-page engine JavaScript.
5. Build the React UI to static files and serve it from FastAPI.
6. Add Claude workspace config, tests, PyInstaller spec, and a Windows CI build.

## 6. Open decisions

1. Chrome driver: Playwright for Python (needs a browser download, or `channel="chrome"` for installed Chrome/Edge) or raw CDP over WebSocket (no extra browser download)?
2. Web UI: ship the prebuilt React bundle, or rewrite it in plain HTML/JS?
3. Prompts: keep Traditional Chinese, translate to English, or make bilingual?
4. Build target: `--onefile` as requested, or `--onedir` + installer? Windows build via GitHub Actions?
5. Scope: port all 37 skills, or only the 2D engines plus `video-clone` and `hyperframes` references?
