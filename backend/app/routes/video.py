"""app/routes/video.py — video generation API (merged SAVS + AVCA + ABCA_V2 engine).

POST /api/video/generate {topic, script, images[], brand, style, tenant}
  -> background render job (zero-key local tier by default)
GET  /api/video/jobs/{id}      -> job status/output
GET  /api/video/jobs           -> all jobs
POST /api/video/jobs/{id}/submit-approval -> route final video through the
  existing two-man approvals flow before publish.
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from ..config import settings
from ..database.approval_repository import ApprovalRepository
from ..database.creative_repository import CreativeRepository
from ..video import brands
from ..video.orchestrator import STYLES, VideoOrchestrator

router = APIRouter(prefix="/api/video", tags=["video"])


class VideoGenerateRequest(BaseModel):
    topic: str = Field(..., min_length=3)
    script: str = Field(..., min_length=20)
    images: List[str] = Field(default_factory=list)
    brand: Optional[str] = None
    style: Optional[str] = None            # reel | explainer | broadcast | brand_story (None = infer)
    tenant: Optional[str] = None
    tier: Optional[str] = None             # local (default) | composer


def get_orchestrator(request: Request) -> VideoOrchestrator:
    orch = getattr(request.app.state, "video_orchestrator", None)
    if orch is None:
        orch = VideoOrchestrator(
            media_dir=settings.video_media_dir,
            render_tier=settings.video_render_tier,
            ffmpeg=settings.video_ffmpeg_path,
            ffprobe=settings.video_ffprobe_path,
            pexels_key=settings.video_pexels_key,
            defaults={"style": settings.video_default_style,
                      "zoom_rate": settings.video_zoom_rate},
        )
        request.app.state.video_orchestrator = orch
    return orch


def get_approval_repo(request: Request) -> ApprovalRepository:
    repo = getattr(request.app.state, "approval_repo", None)
    if repo is None:
        raise HTTPException(status_code=503, detail="approvals not initialized")
    return repo


def get_creative_repo(request: Request) -> CreativeRepository:
    repo = getattr(request.app.state, "creative_repo", None)
    if repo is None:
        raise HTTPException(status_code=503, detail="creative repo not initialized")
    return repo


@router.post("/generate")
def generate_video(req: VideoGenerateRequest, request: Request):
    if not req.images or not any(os.path.exists(p) for p in req.images):
        raise HTTPException(status_code=422, detail="at least one existing image path is required")

    orch = get_orchestrator(request)
    brand = req.brand or settings.video_default_brand
    kit = brands.get(brand)  # unknown brand names fall back to default kit
    style = req.style or orch.choose_style(req.topic, req.script, kit["name"])
    if style not in STYLES:
        style = settings.video_default_style

    usable = [p for p in req.images if os.path.exists(p)]
    job = orch.create_job(req.topic, req.script, usable, kit["name"], style,
                          tenant=req.tenant, tier=req.tier)
    return {
        "job_id": job.job_id,
        "status": job.status,
        "brand": kit["name"],
        "style": style,
        "tenant": req.tenant,
        "images_used": len(usable),
        "poll_url": f"/api/video/jobs/{job.job_id}",
    }


@router.get("/jobs/{job_id}")
def get_job(job_id: str, request: Request):
    job = get_orchestrator(request).get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"unknown job {job_id}")
    from dataclasses import asdict
    return asdict(job)


@router.get("/jobs")
def list_jobs(request: Request):
    from dataclasses import asdict
    return {"jobs": [asdict(j) for j in get_orchestrator(request).list_jobs()]}


@router.post("/jobs/{job_id}/submit-approval")
def submit_approval(job_id: str, request: Request):
    """Route a finished render through the existing two-man approvals flow."""
    orch = get_orchestrator(request)
    job = orch.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"unknown job {job_id}")
    if job.status != "done" or not job.output.get("final_path"):
        raise HTTPException(status_code=409, detail="job has no finished render yet")

    approval_repo = get_approval_repo(request)
    creative_repo = get_creative_repo(request)
    brand_repo = getattr(request.app.state, "brand_repo", None)
    # ensure the video brand exists in the relational brand registry (FK target)
    brand_row = brand_repo.get_brand(job.brand) if brand_repo else None
    if brand_repo is not None and brand_row is None:
        kit = brands.get(job.brand)
        brand_row = brand_repo.create_brand(
            name=job.brand,
            industry="video",
            tone_of_voice=kit.get("tagline", "video"),
            tagline=kit.get("tagline", ""),
        )
    brand_fk_id = brand_row["id"] if brand_row else job.brand
    campaign = creative_repo.create_campaign(
        brand_id=brand_fk_id,
        name=f"video-{job.job_id}",
        objective="VIDEO_PUBLISH",
    )
    brief = creative_repo.create_brief(
        campaign_id=campaign["id"],
        brand_id=brand_fk_id,
        title=f"[video] {job.topic}",
        hook=job.topic[:80],
        core_message=job.output.get("voice_engine", "rendered"),
        call_to_action="Approve for publish",
        target_channels=["video"],
        visual_prompt=f"video render {job.style} tier={job.output.get('tier', 'local')} media={job.output['final_path']}",
    )
    approval = approval_repo.request_approval(
        brief["id"], campaign_id=f"video-{job.job_id}",
        requested_by="video_engine")
    return {"brief_id": brief["id"], "approval": approval,
            "final_path": job.output["final_path"]}


# Serve rendered files from backend/media/ (mounted once at import time).
_media_path = os.path.abspath(settings.video_media_dir)
if os.path.isdir(_media_path):
    router.mount("/media", StaticFiles(directory=_media_path), name="video_media")
