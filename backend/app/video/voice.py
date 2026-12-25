"""app/video/voice.py — zero-key voiceover (SAVS app/audio/tts.py + AVCA engine/voice.py port).

edge-tts (free Microsoft neural voices, no API key) with paced pause injection,
split at sentence boundaries and re-concatenated via ffmpeg concat. If edge-tts
or the network is unavailable, falls back to a deterministic silent track sized
from the brand's words_per_sec so the pipeline always renders (zero-key rule).
"""

from __future__ import annotations

import asyncio
import math
import re
import subprocess
from typing import Callable, Optional


class RenderStepError(RuntimeError):
    pass


def _run(cmd, timeout=180):
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RenderStepError(f"{cmd[0]} failed: {r.stderr[-500:]}")
    return r


def get_audio_duration(audio_path: str, ffprobe: str = "ffprobe") -> float:
    r = _run([ffprobe, "-v", "error", "-show_entries", "format=duration",
              "-of", "default=noprint_wrappers=1:nokey=1", audio_path])
    return float(r.stdout.strip())


def _split_sentences(text: str) -> list[str]:
    sents = re.split(r"(?<=[.!?])\s+", text.strip())
    return [s.strip() for s in sents if s.strip()]


def tts_paced(
    text: str,
    voice: str,
    out_path: str,
    rate: str = "+0%",
    ffmpeg: str = "ffmpeg",
) -> str:
    """Synthesize speech with sentence chunking + ffmpeg concat (SAVS tts_paced)."""
    sentences = _split_sentences(text)
    if not sentences:
        raise RenderStepError("Empty text for TTS")

    from pathlib import Path
    tmp_dir = Path(out_path).parent / "_tts_tmp"
    tmp_dir.mkdir(exist_ok=True)

    async def _one(sentence: str, dest: str) -> None:
        import edge_tts
        await edge_tts.Communicate(sentence, voice, rate=rate).save(dest)

    chunk_paths = []
    try:
        for i, sentence in enumerate(sentences):
            chunk = str(tmp_dir / f"_chunk_{i:03d}.mp3")
            asyncio.run(_one(sentence, chunk))
            chunk_paths.append(chunk)

        concat_file = tmp_dir / "concat.txt"
        with open(concat_file, "w", encoding="utf-8") as f:
            for p in chunk_paths:
                f.write(f"file '{Path(p).resolve().as_posix()}'\n")
        _run([ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file),
              "-c", "copy", out_path], timeout=120)
    finally:
        for p in chunk_paths:
            try:
                os_unlink(p)
            except OSError:
                pass
        try:
            (tmp_dir / "concat.txt").unlink(missing_ok=True)
            tmp_dir.rmdir()
        except OSError:
            pass
    return out_path


def os_unlink(path: str) -> None:
    import os
    os.unlink(path)


def render_voice(
    script: str,
    out_path: str,
    voice: str = "en-US-ChristopherNeural",
    rate: str = "+0%",
    words_per_sec: float = 2.6,
    ffmpeg: str = "ffmpeg",
    ffprobe: str = "ffprobe",
    log: Optional[Callable[[str], None]] = None,
) -> tuple[str, float, str]:
    """Render the voice track. Returns (path, duration_sec, engine).

    engine is 'edge-tts' or 'silent' (deterministic fallback when edge-tts /
    network is unavailable — zero-key guarantee).
    """
    try:
        tts_paced(script, voice, out_path, rate=rate, ffmpeg=ffmpeg)
        return out_path, get_audio_duration(out_path, ffprobe), "edge-tts"
    except Exception as exc:  # graceful zero-key fallback
        if log:
            log(f"[voice] edge-tts unavailable ({exc.__class__.__name__}); using silent track")
        sents = _split_sentences(script)
        words = sum(len(s.split()) for s in sents)
        dur = max(3.0, words / max(0.5, words_per_sec) + 0.35 * max(0, len(sents) - 1))
        r = subprocess.run(
            [ffmpeg, "-y", "-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono",
             "-t", f"{dur:.2f}", "-c:a", "libmp3lame", "-q:a", "6", out_path],
            capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            raise RenderStepError(f"silent voice track failed: {r.stderr[-300:]}")
        return out_path, dur, "silent"
