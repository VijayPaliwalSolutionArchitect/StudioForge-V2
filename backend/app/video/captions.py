"""app/video/captions.py — ASS karaoke captions (AVCA engine/captions.py port).

Word-by-word pop-in via \\K karaoke timing, burned by ffmpeg libass.
Works without forced alignment: word timings are estimated evenly across each
sentence's spoken span (zero-key rule — no faster-whisper dependency).
"""

from __future__ import annotations

import re


def _fmt_ts(t: float) -> str:
    h = int(t // 3600)
    m = int(t % 3600 // 60)
    s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def estimate_word_timings(
    script: str,
    audio_dur: float,
    sentence_boundaries: list[float] | None = None,
) -> list[dict]:
    """Evenly distribute word timings across the audio duration.

    sentence_boundaries: optional list of sentence start offsets (sec) when the
    caller knows per-sentence spans; otherwise words spread over the whole track.
    """
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", script.strip()) if s.strip()]
    words = []
    n_sent = max(1, len(sentences))
    span = audio_dur / n_sent
    for i, sent in enumerate(sentences):
        toks = sent.split()
        if not toks:
            continue
        base = (sentence_boundaries[i] if sentence_boundaries and i < len(sentence_boundaries) else i * span)
        wps = max(1.0, len(toks) / max(0.4, span))
        t = base
        for tok in toks:
            d = 1.0 / wps
            words.append({"word": tok, "start": round(t, 3), "end": round(t + d, 3)})
            t += d
    # clamp to audio duration
    for w in words:
        w["end"] = min(w["end"], audio_dur)
    return words


def build_ass(
    words: list[dict],
    out_path: str,
    width: int = 1080,
    height: int = 1920,
    font: str = "Arial",
    fontsize: int = 54,
    primary: str = "&H00FFFFFF",
    pop_color: str = "&H00CCFF00",
    margin_v: int = 280,
    words_per_line: int = 4,
    gap_break: float = 0.45,
    emph: set | None = None,
) -> str:
    """Build a .ass subtitle file from word timings (AVCA karaoke pop-in)."""
    if emph is None:
        emph = set()

    lines: list[list[dict]] = []
    cur: list[dict] = []
    prev_end = None
    for w in words:
        if prev_end is not None and (w["start"] - prev_end) > gap_break and cur:
            lines.append(cur)
            cur = []
        cur.append(w)
        if len(cur) >= words_per_line:
            lines.append(cur)
            cur = []
        prev_end = w["end"]
    if cur:
        lines.append(cur)

    events = []
    for ln in lines:
        start = ln[0]["start"]
        end = min(words[-1]["end"], ln[-1]["end"] + 0.30)
        parts = []
        for w in ln:
            cs = max(2, int(round((w["end"] - w["start"]) * 100)))
            token = w["word"].strip(".,!?")
            if token in emph:
                parts.append(f"{{\\K{cs}}}{{\\1c{pop_color}}}{token} {{\\1c{primary}}}")
            else:
                parts.append(f"{{\\K{cs}}}{token} ")
        events.append((start, end, "".join(parts).strip()))

    header = f"""[Script Info]
Title: StudioForge karaoke captions
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Pop,{font},{fontsize},{primary},&H000000FF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,3,1,2,60,60,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    body = "".join(
        f"Dialogue: 0,{_fmt_ts(s)},{_fmt_ts(e)},Pop,,0,0,0,,{txt}\n"
        for s, e, txt in events
    )
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(header + body)
    return out_path
