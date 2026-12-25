"""backend/tests/test_video_pipeline.py — merged video engine tests.

No real ffmpeg render in CI: subprocess calls are mocked; the real render is
proven by the smoke script (scripts/video_smoke.py).
"""

from __future__ import annotations

import os
from unittest.mock import patch

import dataclasses
import pytest

from app.video import brands, captions, render_local
from app.video.orchestrator import STYLE_MATRIX, STYLES, VideoOrchestrator

SCRIPT = ("Your pipeline answers questions. But it cannot act. "
          "That is the gap Agentic RAG closes. SHIVAM ITCS builds it.")


def test_brand_registry_merged_kits():
    assert set(["shivamtech", "nathdwaradarshan"]) <= set(brands.KITS)
    kit = brands.get("tech")  # AVCA alias
    assert kit["brand"] == "SHIVAM ITCS"
    assert kit["words_per_sec"] > 0          # ABCA_V2 addition
    assert brands.get("nathdwara")["accent"] == (255, 215, 0)


def test_register_tenant_kit():
    brands.register_kit({"name": "acme", "brand": "ACME", "voice": "en-GB-RyanNeural"},
                        tenant="acme")
    assert brands.get("acme")["tenant"] == "acme"
    assert brands.get("acme")["voice"] == "en-GB-RyanNeural"


def test_style_matrix_covers_all_styles():
    assert set(STYLES) == set(STYLE_MATRIX)
    for name, spec in STYLE_MATRIX.items():
        assert spec["width"] > 0 and spec["fps"] in (24, 30)


def test_choose_style_deterministic():
    orch = VideoOrchestrator(media_dir="backend/media")
    assert orch.choose_style("t", "short script words only", "shivamtech") == "reel"
    long_script = " ".join(["word"] * 250)
    assert orch.choose_style("t", long_script, "shivamtech") == "broadcast"
    assert orch.choose_style("t", "any", "nathdwaradarshan") == "brand_story"


def test_build_plan_round_robins_images(tmp_path):
    a = tmp_path / "a.png"; a.write_bytes(b"x")
    b = tmp_path / "b.png"; b.write_bytes(b"x")
    plan = render_local.build_plan(SCRIPT, [str(a), str(b)])
    assert len(plan) == 4  # 4 sentences
    assert plan[0]["refs"][0] == str(a) and plan[1]["refs"][0] == str(b)


def test_estimate_word_timings_within_audio():
    words = captions.estimate_word_timings("One two. Three four five.", 6.0)
    assert words[0]["start"] >= 0.0
    assert all(w["end"] <= 6.0 + 1e-6 for w in words)
    assert len(words) == 5


def test_build_ass_writes_file(tmp_path):
    words = captions.estimate_word_timings(SCRIPT, 8.0)
    out = tmp_path / "cap.ass"
    captions.build_ass(words, str(out))
    text = out.read_text(encoding="utf-8")
    assert "[Script Info]" in text and "Dialogue: 0," in text


def test_render_local_validates_inputs(tmp_path):
    with pytest.raises(Exception):
        render_local.render_local("t", "", [], str(tmp_path))
    with pytest.raises(Exception):
        render_local.render_local("t", SCRIPT, ["/nonexistent.png"], str(tmp_path))


def test_api_generate_and_poll(monkeypatch, client, tmp_path):
    """API flow with the render job stubbed (no ffmpeg in CI)."""

    @dataclasses.dataclass
    class FakeJob:
        job_id: str = "vid_faket"
        topic: str = "t"
        brand: str = "shivamtech"
        style: str = "reel"
        tenant: object = None
        status: str = "done"
        progress: float = 1.0
        message: str = "rendered (local tier)"
        created_at: float = 0.0
        updated_at: float = 0.0
        output: dict = dataclasses.field(default_factory=lambda: {"final_path": str(tmp_path / "out.mp4")})

    created = {}

    def fake_create_job(self, topic, script, images, brand, style, tenant=None, tier=None):
        created["args"] = (topic, script, images, brand, style, tenant, tier)
        job = FakeJob()
        job.topic, job.brand, job.style = topic, brand, style
        self._jobs[job.job_id] = job
        return job


    with patch.object(VideoOrchestrator, "create_job", fake_create_job):
        img = tmp_path / "slide.png"
        img.write_bytes(b"png")
        r = client.post("/api/video/generate", json={
            "topic": "Agentic RAG explained",
            "script": SCRIPT,
            "images": [str(img)],
            "brand": "shivamtech",
            "style": "reel",
        })
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["job_id"] == "vid_faket" and body["style"] == "reel"
        assert created["args"][3] == "shivamtech"

        r2 = client.get("/api/video/jobs/vid_faket")
        assert r2.status_code == 200
        assert r2.json()["status"] == "done"

    assert client.get("/api/video/jobs/nope").status_code == 404
    # missing image -> 422
    r3 = client.post("/api/video/generate", json={
        "topic": "X topic", "script": SCRIPT, "images": ["/no/such.png"]})
    assert r3.status_code == 422
    assert dataclasses  # silence unused import in some lints


def test_api_generate_rejects_short_inputs(client):
    r = client.post("/api/video/generate", json={"topic": "ab", "script": "x"})
    assert r.status_code == 422
