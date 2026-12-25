"""app/video/kenburns.py — deterministic zoompan + xfade (SAVS app/rendering/kenburns.py port)."""

from __future__ import annotations

import subprocess
from typing import Callable, List, Optional

from .voice import RenderStepError, _run


def ffmpeg_bin() -> str:
    """System ffmpeg preferred; imageio-ffmpeg bundled binary as fallback."""
    try:
        _run(["ffmpeg", "-version"], timeout=10)
        return "ffmpeg"
    except Exception:
        try:
            import imageio_ffmpeg
            return imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            return "ffmpeg"


def zoompan_filter(
    input_path: str,
    output_path: str,
    duration: float,
    fps: int = 24,
    width: int = 1080,
    height: int = 1920,
    zoom_mode: str = "zoom_in",
    zoom_rate: float = 0.012,
    ffmpeg: Optional[str] = None,
) -> None:
    """Ken Burns zoompan on a still image (SAVS proven path)."""
    ff = ffmpeg or ffmpeg_bin()
    frames = max(2, int(duration * fps))
    if zoom_mode == "zoom_in":
        z_expr = f"min(1.0+{zoom_rate}*on,1.14)"
    elif zoom_mode == "zoom_out":
        z_expr = f"max(1.12-{zoom_rate}*on,1.0)"
    else:
        z_expr = "1.0"
    # upscale to 2x target before zoompan to avoid jitter, per SAVS recipe
    cmd = [
        ff, "-y", "-loop", "1", "-i", input_path,
        "-vf", (
            f"scale={width * 2}:{height * 2}:force_original_aspect_ratio=decrease,"
            f"zoompan=z='{z_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
            f"d={frames}:s={width}x{height}:fps={fps},format=yuv420p"
        ),
        "-t", f"{duration:.3f}",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20",
        "-pix_fmt", "yuv420p",
        output_path,
    ]
    _run(cmd, timeout=300)


def probe_duration(path: str, ffprobe: str = "ffprobe") -> float:
    r = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", path],
        capture_output=True, text=True, timeout=10)
    if r.returncode != 0 or not r.stdout.strip():
        raise RenderStepError(f"ffprobe failed on {path}: {r.stderr[-200:]}")
    return float(r.stdout.strip())


def xfade_concat(
    scene_paths: List[str],
    output_path: str,
    transition_duration: float = 0.5,
    fps: int = 24,
    ffprobe: str = "ffprobe",
    log: Optional[Callable[[str], None]] = None,
) -> None:
    """Concatenate scene clips with xfade crossfades (correct cumulative offsets)."""
    if not scene_paths:
        raise RenderStepError("no scenes to concat")
    if len(scene_paths) == 1:
        _run(["ffmpeg", "-y", "-i", scene_paths[0], "-c", "copy", output_path])
        return

    durations = [probe_duration(p, ffprobe) for p in scene_paths]
    inputs: List[str] = []
    for p in scene_paths:
        inputs.extend(["-i", p])

    parts: List[str] = []
    prev = "[0:v]"
    running = durations[0]
    for i in range(1, len(scene_paths)):
        offset = max(0.0, running - transition_duration)
        out_label = f"[v{i}]"
        parts.append(
            f"{prev}[{i}:v]xfade=transition=fade:duration={transition_duration}:offset={offset:.3f}{out_label}"
        )
        prev = out_label
        running = running + durations[i] - transition_duration

    cmd = ["ffmpeg", "-y"] + inputs + [
        "-filter_complex", f"{';'.join(parts)};{prev}format=yuv420p[vout]",
        "-map", "[vout]", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20",
        "-an", output_path,
    ]
    _run(cmd, timeout=900)
    if log:
        log(f"[kenburns] xfade concat done ({len(scene_paths)} scenes)")


def render_scenes(
    images: List[str],
    output_dir: str,
    durations: List[float],
    zoom_modes: List[str],
    fps: int = 24,
    width: int = 1080,
    height: int = 1920,
    zoom_rate: float = 0.012,
) -> str:
    """Render each image as a scene clip, then xfade-concat. Returns concat path."""
    import os
    scene_paths = []
    for i, (img, dur, mode) in enumerate(zip(images, durations, zoom_modes)):
        scene = os.path.join(output_dir, f"_scene_{i:03d}.mp4")
        zoompan_filter(img, scene, dur, fps, width, height, mode, zoom_rate)
        scene_paths.append(scene)
    concat = os.path.join(output_dir, "_concat.mp4")
    xfade_concat(scene_paths, concat, transition_duration=0.5, fps=fps)
    return concat
