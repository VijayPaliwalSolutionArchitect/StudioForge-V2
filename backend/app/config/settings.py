"""app/config/settings.py — StudioForge V2 Configuration Settings.

Defines all configuration parameters using Pydantic Settings.
Allocated ports:
- Backend Service: :8097
- Frontend Workstation: :5179
- Headless ComfyUI Runtime: :8188 (Local host)
"""

from __future__ import annotations
from typing import List
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Immutable typed configuration for StudioForge V2."""

    app_name: str = "StudioForge V2 — Autonomous AI Brand & Media Factory"
    app_version: str = "2.0.0"
    app_port: int = 8097
    app_host: str = "0.0.0.0"
    frontend_port: int = 5179

    # Database
    database_url: str = "sqlite:///./backend/data/studioforge.db"
    enable_wal_mode: bool = True

    # Generative AI Engines
    comfyui_base_url: str = "http://127.0.0.1:8188"
    default_image_model: str = "flux-1-schnell"
    default_sd_checkpoint: str = "sd_xl_base_1.0.safetensors"

    # Creative Governance & Two-Man Rule
    require_two_man_approval_for_paid_ads: bool = True
    min_brand_alignment_score: float = 75.0  # Out of 100

    # Model Budget Pools
    groq_model: str = "groq/llama-3.3-70b-versatile"
    openai_model: str = "gpt-4o-mini"
    claude_model: str = "claude-3-5-sonnet-20241022"
    gemini_model: str = "gemini-2.0-flash"
    local_model: str = "qwen2.5:14b"
    monthly_budget_usd: float = 250.0

    # Video Engine (merged from SAVS + AVCA + ABCA_V2)
    video_ffmpeg_path: str = "ffmpeg"          # system ffmpeg preferred; falls back to imageio-ffmpeg bundle
    video_ffprobe_path: str = "ffprobe"
    video_media_dir: str = "backend/media"     # rendered finals + job workspaces
    video_render_tier: str = "local"           # local (zero-key, default) | composer (AVCA L4)
    video_default_brand: str = "shivamtech"
    video_default_style: str = "reel"          # reel | explainer | broadcast | brand_story
    video_width: int = 1080
    video_height: int = 1920
    video_fps: int = 24
    video_zoom_rate: float = 0.012
    video_max_beat_sec: float = 4.6            # Goldie pacing: no static shot > ~5s
    video_xfade_sec: float = 0.35
    video_tts_voice: str = "en-US-ChristopherNeural"
    video_tts_rate: str = "+0%"
    video_burn_captions: bool = True
    video_pexels_key: str = ""                 # ABCA_V2 b-roll sourcing (optional; empty = owned images only)
    local_model: str = "qwen2.5:14b"

    class Config:
        env_prefix = "STUDIOFORGE_"
        case_sensitive = False


settings = Settings()
