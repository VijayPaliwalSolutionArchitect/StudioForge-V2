"""app/video/render_local.py — StudioForge zero-key renderer (SAVS goldie path port).

Deterministic ffmpeg-only composition:
  script -> beats (sentence-anchored over user images) -> voiceover (edge-tts
  or silent fallback) -> Ken Burns scene clips -> xfade concat -> audio mux ->
  karaoke ASS caption burn -> final MP4 in backend/media/.

No API keys anywhere: without network/edge-tts it still renders (silent voice
track sized from the brand's words_per_sec), which keeps the SAVS zero-key
guarantee.
"""

from __future__ import annotations

import math
import os
import re
import subprocess
from typing import Any, Callable, Dict, List, Optional

from . import brands, captions, kenburns
from .voice import RenderStepError, _run, get_audio_duration, render_voice

XF = 0.35  # crossfade seconds (SAVS goldie pacing)


def split_beats(script: str) -> List[str]:
    """Split script into sentence beats."""
    return [s for s in re.split(r"(?<=[.!?])\s+", script.strip()) if s.strip()]


def build_plan(
    script: str,
    images: List[str],
    max_beat_sec: float = 4.6,
) -> List[Dict[str, Any]]:
    """Anchor each sentence beat to an image (round-robin), expand long beats
    into sub-beats <= max_beat_sec with alternating visuals (SAVS goldie plan)."""
    beats = split_beats(script)
    if not beats:
        raise RenderStepError("empty script")
    imgs = [i for i in images if i and os.path.exists(i)]
    if not imgs:
        raise RenderStepError("no usable input images")

    plan: List[Dict[str, Any]] = []
    for i, sent in enumerate(beats):
        vis = [imgs[i % len(imgs)]]
        alt = imgs[(i + 1) % len(imgs)] if len(imgs) > 1 else vis[0]
        vis.append(alt)
        plan.append({"kind": "owned", "refs": vis, "text": sent})
    return plan


def distribute_durations(
    plan: List[Dict[str, Any]],
    audio_dur: float,
    words_per_line_beats: bool = True,
) -> List[List[Dict[str, Any]]]:
    """Split total audio duration across beats proportional to word counts,
    expanding any beat longer than max_beat_sec into sub-beats."""
    weights = [max(1, len(b["text"].split())) for b in plan]
    total = sum(weights)
    sub: List[List[Dict[str, Any]]] = []
    t = 0.0
    for b, w in zip(plan, weights):
        dur = audio_dur * w / total
        n = max(1, int(math.ceil(dur / 4.6)))
        items = []
        for k in range(n):
            ss = t + dur * k / n
            ee = t + dur * (k + 1) / n
            items.append({
                "ref": b["refs"][k % len(b["refs"])],
                "text": b["text"],
                "start": ss, "end": ee,
            })
        sub.append(items)
        t += dur
    return sub


def render_local(
    topic: str,
    script: str,
    images: List[str],
    out_dir: str,
    brand: str = "shivamtech",
    style: str = "reel",
    width: int = 1080,
    height: int = 1920,
    fps: int = 24,
    zoom_rate: float = 0.012,
    voice_name: str = "en-US-ChristopherNeural",
    voice_rate: str = "+0%",
    burn_captions: bool = True,
    ffmpeg: Optional[str] = None,
    ffprobe: str = "ffprobe",
    log: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """Render one video end to end with the zero-key local path.

    Returns {final_path, duration_sec, size_bytes, voice_engine, scenes}.
    """
    ff = ffmpeg or kenburns.ffmpeg_bin()
    kit = brands.get(brand)
    os.makedirs(out_dir, exist_ok=True)
    work = os.path.join(out_dir, "_work")
    os.makedirs(work, exist_ok=True)
    say = log or (lambda m: None)

    say(f"[render] style={style} brand={kit['brand']} {width}x{height}@{fps}")

    # 1. voiceover
    voice_path = os.path.join(work, "_voiceover.mp3")
    voice_path, audio_dur, engine = render_voice(
        script, voice_path, kit.get("voice", voice_name),
        rate=voice_rate or kit.get("rate", "+0%"),
        words_per_sec=kit.get("words_per_sec", 2.6),
        ffmpeg=ff, ffprobe=ffprobe, log=say)
    say(f"[render] voice {audio_dur:.2f}s via {engine}")

    # 2. plan beats
    plan = build_plan(script, images)
    sub_beats = distribute_durations(plan, audio_dur)
    flat: List[Dict[str, Any]] = [it for group in sub_beats for it in group]

    # 3. Ken Burns clips + xfade (durations compensate crossfade overlap)
    slides: List[str] = []
    clips: List[str] = []
    for i, p in enumerate(flat):
        clip = os.path.join(work, f"_scene_{i:02d}.mp4")
        kenburns.zoompan_filter(
            p["ref"], clip, (p["end"] - p["start"]) + XF, fps, width, height,
            "zoom_in" if i % 2 == 0 else "zoom_out", zoom_rate, ffmpeg=ff)
        clips.append(clip)
    say(f"[render] {len(clips)} scene clips")

    concat_path = os.path.join(work, "_concat.mp4")
    kenburns.xfade_concat(clips, concat_path, XF, fps, ffprobe=ffprobe, log=say)

    # 4. mux video + voice
    muxed = os.path.join(work, "_muxed.mp4")
    _run([ff, "-y", "-i", concat_path, "-i", voice_path,
          "-c:v", "copy", "-c:a", "aac", "-b:a", "128k",
          "-shortest", "-movflags", "+faststart", muxed], timeout=300)

    # 5. captions
    final = os.path.join(out_dir, _final_name(topic, style, brand))
    if burn_captions:
        words = captions.estimate_word_timings(script, audio_dur)
        ass_path = os.path.join(work, "_captions.ass")
        captions.build_ass(words, ass_path, width=width, height=height,
                           font=os.path.basename(kit.get("font_reg", "Arial")),
                           primary=kit.get("ass_primary", "&H00FFFFFF"))
        # run from the work dir so the ass filename has no drive colon
        # (Windows drive letters break subtitles filter option parsing)
        r = subprocess.run(
            [ff, "-y", "-i", muxed, "-vf", "subtitles=_captions.ass", "-c:a", "copy", final],
            capture_output=True, text=True, timeout=600, cwd=work)
        if r.returncode != 0:
            say("[render] caption burn failed; shipping muxed cut")
            _run([ff, "-y", "-i", muxed, "-c", "copy", final])
    else:
        _run([ff, "-y", "-i", muxed, "-c", "copy", final])

    dur = kenburns.probe_duration(final, ffprobe)
    size = os.path.getsize(final)
    say(f"[render] final {final} ({dur:.1f}s, {size / 1e6:.2f} MB)")
    return {
        "final_path": final,
        "duration_sec": round(dur, 2),
        "size_bytes": size,
        "voice_engine": engine,
        "scenes": len(clips),
    }


def _final_name(topic: str, style: str, brand: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", (topic or "video").lower()).strip("_")[:40] or "video"
    return f"{brand}_{style}_{slug}.mp4"


def _ass_filter_path(path: str) -> str:
    p = path.replace("\\", "/")
    # subtitles filter needs ':' escaped on Windows drive letters
    return p.replace(":", "\\:")
