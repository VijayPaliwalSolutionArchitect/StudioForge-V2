"""app/video/composer.py — AVCA L4Composer port (Layer-3 FFmpeg composition + QC).

Composes a final video from a scene plan produced by the orchestrator: normalize
scene clips, xfade-concat, mux audio, burn ASS subtitles, then QC (duration +
size + stream sanity). Shares its building blocks with the zero-key renderer;
the tier difference is orchestration richness, not rendering mechanics.
"""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from . import brands, captions, kenburns
from .voice import _run


@dataclass
class CompositionResult:
    final_path: str
    duration_sec: float
    size_bytes: int
    qc_passed: bool
    qc_details: Dict[str, Any] = field(default_factory=dict)
    cost_usd: float = 0.0


class L4Composer:
    """Layer 3: FFmpeg composition with QC (AVCA port, brand kits from .brands)."""

    def __init__(self, ffmpeg: Optional[str] = None, ffprobe: str = "ffprobe"):
        self.ffmpeg = ffmpeg or kenburns.ffmpeg_bin()
        self.ffprobe = ffprobe

    def _get_kit(self, brand: str) -> Dict[str, Any]:
        return brands.get(brand)

    def qc(self, path: str, min_duration: float = 0.5) -> Dict[str, Any]:
        details: Dict[str, Any] = {"path": path}
        try:
            dur = kenburns.probe_duration(path, self.ffprobe)
        except Exception as exc:
            details["error"] = str(exc)
            return {"qc_passed": False, **details}
        size = os.path.getsize(path)
        # stream sanity: has a video stream (audio optional for silent renders)
        r = subprocess.run(
            [self.ffprobe, "-v", "error", "-select_streams", "v",
             "-show_entries", "stream=codec_name,width,height",
             "-of", "csv=p=0", path],
            capture_output=True, text=True, timeout=10)
        stream = r.stdout.strip() if r.returncode == 0 else ""
        ok = dur >= min_duration and size > 10_000 and bool(stream)
        details.update({"duration_sec": round(dur, 2), "size_bytes": size,
                        "video_stream": stream.split(",")[0] if stream else None})
        return {"qc_passed": ok, **details}

    def compose(
        self,
        scene_images: List[str],
        durations: List[float],
        voice_path: str,
        script: str,
        audio_dur: float,
        out_dir: str,
        brand: str = "shivamtech",
        width: int = 1080,
        height: int = 1920,
        fps: int = 24,
        zoom_rate: float = 0.012,
        burn_captions: bool = True,
        final_name: str = "final.mp4",
    ) -> CompositionResult:
        """Full composition pass over per-scene durations + voice track."""
        kit = self._get_kit(brand)
        os.makedirs(out_dir, exist_ok=True)
        work = os.path.join(out_dir, "_work")
        os.makedirs(work, exist_ok=True)

        clips: List[str] = []
        for i, (img, dur) in enumerate(zip(scene_images, durations)):
            clip = os.path.join(work, f"_scene_{i:02d}.mp4")
            kenburns.zoompan_filter(img, clip, dur + 0.35, fps, width, height,
                                    "zoom_in" if i % 2 == 0 else "zoom_out",
                                    zoom_rate, ffmpeg=self.ffmpeg)
            clips.append(clip)

        concat = os.path.join(work, "_concat.mp4")
        kenburns.xfade_concat(clips, concat, 0.35, fps, ffprobe=self.ffprobe)

        muxed = os.path.join(work, "_muxed.mp4")
        if voice_path and os.path.exists(voice_path):
            _run([self.ffmpeg, "-y", "-i", concat, "-i", voice_path,
                  "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
                  "-shortest", "-movflags", "+faststart", muxed], timeout=300)
        else:
            _run([self.ffmpeg, "-y", "-i", concat, "-c", "copy", muxed])

        final = os.path.join(out_dir, final_name)
        if burn_captions and voice_path and os.path.exists(voice_path):
            words = captions.estimate_word_timings(script, audio_dur)
            ass_path = os.path.join(work, "_captions.ass")
            captions.build_ass(words, ass_path, width=width, height=height,
                               primary=kit.get("ass_primary", "&H00FFFFFF"))
            # cwd=work so the ass filename has no Windows drive colon
            r = subprocess.run(
                [self.ffmpeg, "-y", "-i", muxed, "-vf", "subtitles=_captions.ass",
                 "-c:a", "copy", final],
                capture_output=True, text=True, timeout=600, cwd=work)
            if r.returncode != 0:
                _run([self.ffmpeg, "-y", "-i", muxed, "-c", "copy", final])
        else:
            _run([self.ffmpeg, "-y", "-i", muxed, "-c", "copy", final])

        qc = self.qc(final)
        return CompositionResult(
            final_path=final,
            duration_sec=qc.get("duration_sec", 0.0),
            size_bytes=qc.get("size_bytes", 0),
            qc_passed=qc.get("qc_passed", False),
            qc_details=qc,
        )
