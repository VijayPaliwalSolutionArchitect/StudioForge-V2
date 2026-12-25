"""app/video/orchestrator.py — pipeline orchestrator (AVCA L4Orchestrator port).

Given topic + script + images, chooses the style (reel / explainer / broadcast /
brand_story) and dispatches to the render tier:
  - 'local' (default, zero-key): render_local.render_local (SAVS path)
  - 'composer': L4Composer composition over per-scene durations (AVCA path)
Runs jobs in background threads; status is tracked in an in-memory registry
(JobStatus) and written as JSON next to the output so status survives restarts.
LLM steps are optional and local-first (Ollama qwen before any paid provider);
when Ollama is absent the deterministic beat plan is used untouched.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Dict, List, Optional

from ..config import settings
from ..llm.router import ModelRouter
from . import brands
from .composer import L4Composer
from .render_local import build_plan, distribute_durations, render_local, split_beats
from .voice import get_audio_duration, render_voice

STYLES = ("reel", "explainer", "broadcast", "brand_story")

# Style matrix: resolution / fps / pacing / captions / tier emphasis
STYLE_MATRIX = {
    "reel":        {"width": 1080, "height": 1920, "fps": 24, "max_beat_sec": 4.6,
                    "captions": True,  "voice_rate": "+10%", "note": "vertical short, punchy"},
    "explainer":   {"width": 1280, "height": 720,  "fps": 24, "max_beat_sec": 6.0,
                    "captions": True,  "voice_rate": "+0%",  "note": "landscape, slower beats"},
    "broadcast":   {"width": 1920, "height": 1080, "fps": 30, "max_beat_sec": 5.0,
                    "captions": False, "voice_rate": "+0%",  "note": "clean 16:9, no burn-ins"},
    "brand_story": {"width": 1080, "height": 1920, "fps": 24, "max_beat_sec": 7.0,
                    "captions": True,  "voice_rate": "+4%",  "note": "warm, brand-forward"},
}


@dataclass
class JobStatus:
    job_id: str
    topic: str
    brand: str
    style: str
    tenant: Optional[str]
    status: str = "queued"          # queued | rendering | done | failed
    progress: float = 0.0
    message: str = ""
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    output: Dict[str, Any] = field(default_factory=dict)

    def touch(self, status=None, message=None, progress=None, output=None):
        if status:
            self.status = status
        if message is not None:
            self.message = message
        if progress is not None:
            self.progress = progress
        if output is not None:
            self.output = output
        self.updated_at = time.time()


class VideoOrchestrator:
    """Job registry + pipeline dispatch (AVCA orchestrator role, adapted)."""

    def __init__(self, media_dir: str, render_tier: str = "local",
                 ffmpeg: Optional[str] = None, ffprobe: str = "ffprobe",
                 pexels_key: str = "", defaults: Optional[Dict[str, Any]] = None):
        self.media_dir = media_dir
        self.render_tier = render_tier
        self.ffmpeg = ffmpeg
        self.ffprobe = ffprobe
        self.pexels_key = pexels_key
        self.defaults = defaults or {}
        self._jobs: Dict[str, JobStatus] = {}
        self._lock = threading.Lock()
        os.makedirs(media_dir, exist_ok=True)

    # --- job registry -------------------------------------------------
    def create_job(self, topic: str, script: str, images: List[str],
                   brand: str, style: str, tenant: Optional[str] = None,
                   tier: Optional[str] = None) -> JobStatus:
        job_id = f"vid_{uuid.uuid4().hex[:10]}"
        job = JobStatus(job_id=job_id, topic=topic, brand=brand,
                        style=style if style in STYLES else self.defaults.get("style", "reel"),
                        tenant=tenant)
        with self._lock:
            self._jobs[job_id] = job
        thread = threading.Thread(
            target=self._run_job,
            args=(job, topic, script, images, tier or self.render_tier),
            daemon=True, name=f"render-{job_id}")
        job.touch(status="queued", message="queued for render")
        thread.start()
        return job

    def get_job(self, job_id: str) -> Optional[JobStatus]:
        with self._lock:
            return self._jobs.get(job_id)

    def list_jobs(self) -> List[JobStatus]:
        with self._lock:
            return sorted(self._jobs.values(), key=lambda j: -j.created_at)

    # --- pipeline -----------------------------------------------------
    def choose_style(self, topic: str, script: str, brand: str) -> str:
        """Deterministic style inference (no LLM needed): short+vertical-ish
        topics -> reel; long scripts -> explainer; heritage brands -> brand_story."""
        if brand == "nathdwaradarshan":
            return "brand_story"
        words = len(script.split()) if script else 0
        if words <= 90:
            return "reel"
        if words <= 220:
            return "explainer"
        return "broadcast"

    @staticmethod
    def _ollama_available() -> bool:
        try:
            import urllib.request
            with urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=2):
                return True
        except Exception:
            return False

    def llm_enhance_script(self, script: str) -> str:
        """Local-first LLM script enhancement through the existing llm router.

        Ollama qwen is tried before any paid provider; when Ollama is absent or
        errors, the original script is returned unchanged (deterministic render
        must never block on an LLM).
        """
        router = ModelRouter()
        try:
            import urllib.request
            model = (settings.local_model or "qwen3:8b")
            payload = json.dumps({
                "model": model,
                "prompt": (
                    "Tighten this video script for spoken delivery. Keep every "
                    "fact, keep it under the same length, output only the script.\n\n"
                    + script),
                "stream": False,
            }).encode()
            req = urllib.request.Request(
                "http://127.0.0.1:11434/api/generate", data=payload,
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=120) as r:
                text = json.loads(r.read().decode()).get("response", "").strip()
            if text:
                router.route_copywriting("offline_airgap", script)  # ledger: $0 local
                return text
        except Exception:
            pass
        return script

    def plan_scenes(self, script: str, images: List[str],
                    max_beat_sec: float = 4.6) -> List[Dict[str, Any]]:
        """Deterministic beat plan shared by both tiers."""
        plan = build_plan(script, images)
        return plan

    def _estimate_durations(self, plan: List[Dict[str, Any]], audio_dur: float,
                            max_beat_sec: float) -> tuple[List[List[Dict[str, Any]]], List[str], List[float]]:
        groups = distribute_durations(plan, audio_dur)
        images, durs = [], []
        for g in groups:
            for it in g:
                images.append(it["ref"])
                durs.append(it["end"] - it["start"])
        return groups, images, durs

    def _run_job(self, job: JobStatus, topic: str, script: str, images: List[str],
                 tier: str) -> None:
        say = lambda m: job.touch(message=str(m)[-300:], status="rendering")
        try:
            out_dir = os.path.join(self.media_dir, job.job_id)
            os.makedirs(out_dir, exist_ok=True)
            sm = STYLE_MATRIX.get(job.style, STYLE_MATRIX["reel"])

            if tier == "composer":
                job.touch(status="rendering", message="composer tier: voice + scenes")
                voice_path = os.path.join(out_dir, "_work", "_voiceover.mp3")
                os.makedirs(os.path.dirname(voice_path), exist_ok=True)
                kit = brands.get(job.brand)
                voice_path, audio_dur, engine = render_voice(
                    script, voice_path, kit.get("voice"),
                    rate=sm["voice_rate"] or kit.get("rate", "+0%"),
                    words_per_sec=kit.get("words_per_sec", 2.6),
                    ffmpeg=self.ffmpeg, ffprobe=self.ffprobe, log=say)
                plan = build_plan(script, images)
                _, scene_images, durs = self._estimate_durations(plan, audio_dur, sm["max_beat_sec"])
                composer = L4Composer(ffmpeg=self.ffmpeg, ffprobe=self.ffprobe)
                result = composer.compose(
                    scene_images, durs, voice_path, script, audio_dur, out_dir,
                    brand=job.brand, width=sm["width"], height=sm["height"],
                    fps=sm["fps"], burn_captions=sm["captions"],
                    final_name=_slug_name(topic, job))
                job.touch(status="done", progress=1.0, message="rendered (composer tier)",
                          output={"final_path": result.final_path,
                                  "duration_sec": result.duration_sec,
                                  "size_bytes": result.size_bytes,
                                  "qc_passed": result.qc_passed,
                                  "voice_engine": engine, "scenes": len(scene_images),
                                  "tier": "composer", "style": job.style})
            else:
                job.touch(status="rendering", progress=0.05, message="local zero-key tier")
                if self._ollama_available():
                    script = self.llm_enhance_script(script)  # local-first, non-blocking fallback
                result = render_local(
                    topic, script, images, out_dir, brand=job.brand, style=job.style,
                    width=sm["width"], height=sm["height"], fps=sm["fps"],
                    zoom_rate=self.defaults.get("zoom_rate", 0.012),
                    voice_rate=sm["voice_rate"], burn_captions=sm["captions"],
                    ffmpeg=self.ffmpeg, ffprobe=self.ffprobe, log=say)
                result["tier"] = "local"
                result["style"] = job.style
                job.touch(status="done", progress=1.0, message="rendered (local tier)",
                          output=result)
            self._write_manifest(job)
        except Exception as exc:
            job.touch(status="failed", message=f"{exc.__class__.__name__}: {exc}")
            self._write_manifest(job)

    def _write_manifest(self, job: JobStatus) -> None:
        out_dir = os.path.join(self.media_dir, job.job_id)
        try:
            with open(os.path.join(out_dir, "job.json"), "w", encoding="utf-8") as f:
                json.dump(asdict(job), f, indent=2, ensure_ascii=False)
        except OSError:
            pass


def _slug_name(topic: str, job: JobStatus) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", (topic or "video").lower()).strip("_")[:40] or "video"
    return f"{job.brand}_{job.style}_{slug}.mp4"
