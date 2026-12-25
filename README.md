# 🎨 StudioForge V2 — Autonomous AI Brand & Media Factory

[![CI](https://github.com/VijayPaliwalSolutionArchitect/StudioForge-V2/actions/workflows/ci.yml/badge.svg)](https://github.com/VijayPaliwalSolutionArchitect/StudioForge-V2/actions/workflows/ci.yml)
[![Tests: 41 Passed](https://img.shields.io/badge/tests-41%20passed-brightgreen.svg)](#)
[![Evals: 4/4 Passed](https://img.shields.io/badge/evals-4%2F4%20passed-brightgreen.svg)](#)
[![ComfyUI Ready](https://img.shields.io/badge/ComfyUI-Flux%2FSDXL%20Synthesizer-purple.svg)](#)
[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](#)
[![React 18](https://img.shields.io/badge/react-18.3-61dafb.svg)](#)

> **Enterprise AI Brand & Media Factory:** Full creative operations platform managing brand guidelines, forbidden word scanners, ComfyUI latent diffusion prompt synthesis (16:9, 1:1, 9:16), Two-Man Rule Creative Director approvals on paid ads, and multi-channel social publishing.

---

## 🚀 Quick Start

### 1. Backend Service (Port :8097)
```bash
cd backend
pip install -r requirements.txt
python -m uvicorn app.main:app --port 8097 --reload
```

### 2. Frontend Workstation (Port :5179)
```bash
cd frontend
npm install
npm run dev
```

### 3. Run Automated 41-Test Suite & Hard Evals Gate
```bash
cd backend
python -m pytest tests/ -v
python ../evals/run_evals.py
```

---

## 🎬 Video Engine (merged from SAVS + AVCA + ABCA_V2)

The video render engines of three provenance projects are merged into one package,
`backend/app/video/`, exposed via the `/api/video` routes:

| Submodule | Provenance | Role |
|---|---|---|
| `render_local.py` | **SAVS** (`_savs_goldie.py` zero-key path) | **Default renderer.** Pure ffmpeg + edge-tts (free, no key). Silent-voice fallback when offline — always renders. |
| `composer.py` | **AVCA** (`engine/l4_composer.py`) | L4 composer tier: scene plan → normalize → xfade → mux → ASS burn → QC. |
| `orchestrator.py` | **AVCA** (`engine/l4_orchestrator.py`) | Job orchestration: given topic+script+images, infers style, dispatches tier, tracks job status (in-memory + `job.json` manifest). |
| `voice.py` | **SAVS** `app/audio/tts.py` + **AVCA** `engine/voice.py` | edge-tts with sentence-chunked pause injection + duration probe. |
| `captions.py` | **AVCA** `engine/captions.py` | Karaoke `\K` ASS word pop-in; timings estimated (no whisper dependency). |
| `kenburns.py` | **SAVS** `app/rendering/kenburns.py` | zoompan Ken Burns scenes + xfade concat with correct cumulative offsets. |
| `brands.py` | **AVCA** `engine/brands.py` + **ABCA_V2** `engine/brands.py` | ONE merged brand registry (KITS/ALIASES + `register_kit()` tenant pattern, `words_per_sec`). |
| `broll.py` | **ABCA_V2** `fetch_broll.py` | Pexels b-roll sourcing with ≥1600px verification; graceful owned-image fallback without a key. |

LLM steps are **local-first**: Ollama (qwen3) is used when present; otherwise the
deterministic beat plan renders untouched. Final publish goes through the existing
Two-Man approvals flow (`POST /api/video/jobs/{id}/submit-approval`).

### Style matrix

| Style | Resolution | FPS | Max beat | Captions | Voice rate | Use for |
|---|---|---|---|---|---|---|
| `reel` | 1080×1920 | 24 | 4.6s | yes | +10% | vertical shorts, punchy B2B |
| `explainer` | 1280×720 | 24 | 6.0s | yes | +0% | landscape walkthroughs |
| `broadcast` | 1920×1080 | 30 | 5.0s | no | +0% | clean 16:9, no burn-ins |
| `brand_story` | 1080×1920 | 24 | 7.0s | yes | +4% | warm brand-forward stories |

Style is inferred automatically (short script → reel, long → broadcast, heritage
brand → brand_story) or forced via the `style` field.

### Usage

```bash
curl -X POST http://localhost:8097/api/video/generate \
  -H "Content-Type: application/json" \
  -d '{
    "topic": "Agentic RAG explained",
    "script": "Your RAG pipeline answers questions. Agentic RAG closes the gap. SHIVAM ITCS builds it.",
    "images": ["C:/path/to/shot1.png", "C:/path/to/shot2.png"],
    "brand": "shivamtech",
    "style": "reel",
    "tenant": "shivamtech"
  }'
# -> {"job_id": "vid_...", "poll_url": "/api/video/jobs/vid_...", ...}

curl http://localhost:8097/api/video/jobs/vid_<id>   # status: queued|rendering|done|failed
curl -X POST http://localhost:8097/api/video/jobs/vid_<id>/submit-approval  # two-man publish gate
```

Rendered MP4s land in `backend/media/<job_id>/` (config: `VIDEO_*` settings in
`backend/app/config/settings.py`; ffmpeg path, output dir, tier selection).

### Acceptance proof (real render)

```bash
cd backend && .venv/Scripts/python scripts/video_smoke.py
# -> final backend/media/shivamtech_reel_studioforge_zero_key_smoke.mp4
#    20.0s, h264 540x960 + AAC voice, captions burned, ~1 MB
```

Tests: `backend/tests/test_video_pipeline.py` (mocked ffmpeg, no real render in CI).
