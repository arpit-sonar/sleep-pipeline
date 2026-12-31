# Sleep Pipeline — n8n Practice Project for Generative Audio & Video

I built this as a practice project to learn three things together: designing a small n8n workflow, generating audio programmatically, and manipulating images/video with code. The goal was to see whether a low-code orchestrator (n8n) can reliably drive a local Python media-generation script end to end: form submission in, finished video package out, with QC checks and a paper trail for every run.

## Demo

![Sleep Pipeline demo : Execute Workflow, pipeline render, QC approval](docs/sleep-pipeline-demo-excerpt.gif)

Full video (66s, silent with captions): [sleep-pipeline-demo-final.mp4](docs/sleep-pipeline-demo-final.mp4)

The clip shows the real chain: the workflow is executed, the form is submitted (`sleep` / 30s), the local pipeline renders, the manifest is parsed, and the QC gate marks the package `approved_package_ready`. The render wait is sped up and the Approve output is zoomed in at the end; a results card closes the video.

## What I tried

1. **A single Python pipeline script** (`scripts/pipeline.py`) that, per run:
   - composes ambient audio from sine-wave chord pads, filtered noise, and (for some presets) a beat pulse/arpeggio using NumPy;
   - renders a looping, slowly-zooming video from a still image with FFmpeg, plus a Pillow thumbnail with the title on it;
   - optionally asks the Gemini API for title/description/tags, falling back to built-in templates when no key is set or the flag `--no-metadata-api` is passed;
   - runs QC (file size, duration within 4s of target, audio+video streams present) and writes `manifest.json` + one row in `outputs/jobs.csv` for every job.
2. **Three presets with different characters:** `sleep` (soft pads), `focus` (pads + rain noise + 60 BPM pulse), `nightdrive` (pads + arpeggio + 84 BPM pulse).
3. **n8n orchestration** instead of running the script by hand: a form trigger collects preset + seconds, a Code node sanitizes input and builds the exact command, an Execute Command node runs the script locally, another Code node parses the manifest JSON from stdout, and an IF node routes pass → approve / fail → stop-with-error.

## The workflow

| Node | Role |
| --- | --- |
| On form submission (n8n Form) | `Preset` dropdown (sleep/focus/nightdrive) + `Seconds` number (default 60) |
| Sanitize Input (Code) | Allowlist preset, clamp seconds to 5–600, build the venv Python command |
| Run Pipeline (Execute Command) | Runs the command once; returns exitCode/stdout/stderr |
| Parse Manifest (Code) | Parses stdout JSON into a clean manifest; safe failure object if unparsable |
| QC Pass? (IF) | `qc_pass == true`, Convert types ON |
| Approve Package (Code, true branch) | Adds `status: approved_package_ready` |
| Stop and Error (false branch) | Halts with `QC failed: <qc_errors>` : a bad package never passes silently |

## What worked / sample results

Each node was tested on its own first (sanitize output, a standalone 60s Execute Command run, manifest parsing, IF true-branch), then the full form-to-approval chain. Sample full-workflow runs from `outputs/jobs.csv`:

| Timestamp (UTC) | Job ID | Preset | Target | Render | QC pass | Metadata source |
| --- | --- | --- | --- | --- | --- | --- |
| 2026-12-31 09:18:54 | job_20261231_091842 | sleep | 30s | 12.2s | True | fallback-template |
| 2026-12-31 09:27:22 | job_20261231_092708 | focus | 30s | 13.5s | True | fallback-template |
| 2026-12-31 09:28:13 | job_20261231_092803 | nightdrive | 20s | 10.3s | True | fallback-template |

All recorded runs: `qc_errors=[]`, rights recorded as `original/procedural`, API cost ₹0 in demo mode (local compute only, fallback-template metadata). A standalone 60s sleep render through the Execute Command node took 21.8s.

## Run it locally

Prerequisites: Python 3.11+, FFmpeg, Node 18+.

```
winget install --id Gyan.FFmpeg -e
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python scripts\pipeline.py --preset sleep --seconds 30 --no-metadata-api
```

Start n8n (pinned 1.123.113 via Corepack/pnpm):

```
$env:COREPACK_ENABLE_DOWNLOAD_PROMPT='0'
corepack pnpm config set --global block-exotic-subdeps false
$env:npm_config_block_exotic_subdeps='false'
corepack pnpm dlx n8n@1.123.113
```

Open http://localhost:5678, import `workflows/sleep-pipeline.json`. Then Execute Workflow and submit the test form.

## Limitations I know of

- **Approval is a QC gate, not a full human-in-the-loop UI:** passing QC sets `approved_package_ready` automatically; the operator still reviews the manifest/files before using a package. There is no separate approval inbox/notification yet.
- **Local-only form:** Authentication is `None` and the test form is meant for localhost practice, not public deployment.
- **Simple sound design:** pads/noise/pulse are pleasant loops but musically basic; the loop crossfade makes audio ~2s shorter than target (QC tolerance absorbs this), and random phase/noise means runs are similar but not bit-identical.
- **Simple visuals:** one still image with a slow zoom (720p). No scene cuts, no text animation in the video itself.
- **Metadata API not evaluated:** recorded runs used `--no-metadata-api` fallback templates (₹0). Gemini output quality/cost per run has not been measured yet.
- **No queueing/retries/database:** single-item Execute Once, local filesystem + CSV log, no concurrent jobs, and the error branch is wired but was not triggered by the sample runs (all passed QC).
- **No automated tests:** validation so far is running the presets and inspecting outputs/QC/manifests.

## What I want to try next

- A real approval step: n8n Wait node (resume-form link) or a notification (email/chat) before Approve, plus a Form Ending node that returns the manifest JSON to the submitter.
- Production-style form: authentication, production URL, per-item execution with timeouts/retries, and moving job tracking from CSV into a small database/queue.
- Better audio: melody/chord-control per preset, listening-based tuning, true loudness measurement (LUFS) in QC instead of only loudnorm-on-render.
- Better visuals: multiple images with crossfades, generated gradient/texture variants, 1080p option, and thumbnail variants.
- Metadata experiment: run Gemini vs templates side by side with a key, track cost/latency per run in `jobs.csv`, and review titles before publishing.
- Packaging: relative/env-based paths so the workflow runs on any folder, a seed option for reproducible renders, and a couple of short sample clips checked into Releases.

## Rights and legalities

- **Audio is original and procedural:** synthesized in code from sine waves and filtered noise. No samples, loops, recordings, or third-party music are used. Each manifest records this in its `rights` field (`original/procedural` in `jobs.csv`).
- **Images:** thumbnails/videos use either the project owner's own images in `assets/*.jpg` (only commit assets you own or are licensed to use) or Pillow-generated starfield artwork from `make_artwork`. No stock photos are bundled.
- **Fonts:** thumbnail text is rendered locally with a system font (Arial Bold on Windows, DejaVu fallback on Linux). Font files themselves are not redistributed in this repo, only the rendered raster output on the creator's machine.
- **Libraries/tools:** the code uses Python, NumPy, Pillow, and requests (permissive open-source licenses), and FFmpeg locally for encoding. This repo contains no vendored binaries; anyone redistributing FFmpeg/x264 builds should check their respective license terms.
- **No secrets in the repo:** the exported workflow contains no API keys or credentials; `.env` is gitignored and `.env.example` only shows placeholder variable names. If you enable the Gemini option, you are responsible for complying with the provider's terms for your API key and outputs.
- **Publishing generated content:** the creator is responsible for platform rules where anything generated here is uploaded, for example AI/synthetically-generated-content disclosures and reused-content policies on video platforms, plus any trademark/copyright issues in titles or artwork. This README is project documentation, not legal advice.
- **Privacy:** the demo workflow runs locally and the form only collects preset + seconds. Manifests and `jobs.csv` stay on the creator's machine unless deliberately shared.

## Files

- `scripts/pipeline.py` — audio + artwork + thumbnail + video render + QC + manifest/jobs logging
- `workflows/sleep-pipeline.json` — exported n8n workflow (no credentials; demo-safe)
- `assets/` — owner artwork used as the looping image per preset
- `docs/` — demo GIF preview + full demo MP4 linked above
- `outputs/` — generated jobs (gitignored; regenerate locally with the commands above)
