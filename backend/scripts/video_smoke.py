"""scripts/video_smoke.py — real end-to-end render through the zero-key path.

Usage: .venv/Scripts/python scripts/video_smoke.py
Renders a short 540x960 reel into backend/media/ using local ffmpeg + edge-tts
(silent fallback if edge-tts/network is unavailable). This is the acceptance
proof for the merged video engine.
"""
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.video.render_local import render_local  # noqa: E402

SCRIPT = (
    "StudioForge renders video without any API keys. "
    "The script becomes beats, each beat gets a Ken Burns scene. "
    "The voiceover is edge T T S, or silent when offline. "
    "Final assembly is pure ffmpeg. That is the zero key guarantee."
)

IMAGES = [
    os.path.join(ROOT, "media", "smoke_in", "one.png"),
    os.path.join(ROOT, "media", "smoke_in", "two.png"),
]


def main():
    t0 = time.time()
    out = os.path.join(ROOT, "media")
    result = render_local(
        "StudioForge zero key smoke",
        SCRIPT, IMAGES, out,
        brand="shivamtech", style="reel",
        width=540, height=960, fps=24, zoom_rate=0.012,
        burn_captions=True,
        log=lambda m: print(m, flush=True),
    )
    result["render_seconds"] = round(time.time() - t0, 1)
    print("SMOKE_RESULT:", result)
    return 0 if os.path.exists(result["final_path"]) and result["size_bytes"] > 10000 else 1


if __name__ == "__main__":
    sys.exit(main())
