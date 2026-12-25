"""app/video/brands.py — merged brand registry (AVCA engine/brands.py + ABCA_V2 engine/brands.py).

Single source of truth for brand kits inside StudioForge. Ported from the
dual-brand matrix (AVCA is the origin; ABCA_V2 added tenant-relative asset dirs
and words_per_sec duration estimation) with the AVCA registry mechanism kept:
KITS + ALIASES + get(). Custom tenants can register their own kit at runtime
(multi-tenant pattern from ABCA_V2 config/config.yaml).

Kit contents are self-contained (no absolute paths to external projects):
asset dirs resolve under backend/media/<brand>/ so the zero-key renderer works
with or without the original asset libraries.
"""

from __future__ import annotations

import os
from typing import Dict, Any

_FW = "C:/Windows/Fonts"


def _default_assets_dir() -> str:
    # backend/app/video/brands.py -> backend/media
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.normpath(os.path.join(here, "..", "..", "..", "media"))


_ASSETS = _default_assets_dir()

SHIVAMTECH: Dict[str, Any] = {
    "name": "shivamtech",
    "brand": "SHIVAM ITCS",
    "tagline": "AI-AUGMENTED SOFTWARE SYSTEMS",
    "cta": "Build AI-Augmented Systems → shivamitcs.in",
    "url": "shivamitcs.in",
    "font_bold": f"{_FW}/arialbd.ttf",
    "font_reg": f"{_FW}/arial.ttf",
    "font_code": f"{_FW}/consola.ttf",
    "accent": (0, 255, 204),        # #00FFCC cyan
    "accent2": (0, 127, 255),       # #007FFF neon blue
    "primary_rgb": (0, 127, 255),
    "ass_primary": "&H00FF7F00",    # &HAABBGGRR for ASS
    "ass_active": "&H00CCFF00",
    "watermark_color": "0xF5B301",
    "bgm": os.path.join(_ASSETS, "shivamtech", "music", "bgm_futuristic.mp3"),
    "sfx_dir": os.path.join(_ASSETS, "shivamtech", "sfx"),
    "images_dir": os.path.join(_ASSETS, "shivamtech", "images"),
    "bubble_ring": (0, 255, 204),
    "card_bg_top": (13, 17, 28),
    "card_bg_bottom": (4, 6, 12),
    "emph": {"10×", "8×", "3×", "90%", "80%", "2026", "2024", "RAG", "sqlite",
             "AI", "claims", "fraud", "minutes"},
    "voice": "en-US-ChristopherNeural",
    "rate": "+10%",
    "words_per_sec": 2.6,
    "pauses": {"comma": 0.0, "period": 0.15, "emph": 0.25},
}

NATHWARADARSHAN: Dict[str, Any] = {
    "name": "nathdwaradarshan",
    "brand": "NATHdwara DARSHAN",
    "tagline": "AUTHENTIC HERITAGE & ANTIQUES",
    "cta": "Explore Authentic Heritage & Antiques → nathdwaradarshan.com",
    "url": "nathdwaradarshan.com",
    "font_bold": f"{_FW}/georgiab.ttf",
    "font_reg": f"{_FW}/georgia.ttf",
    "font_code": f"{_FW}/consola.ttf",
    "accent": (255, 215, 0),        # #FFD700 sacred gold
    "accent2": (255, 87, 34),       # #FF5722 royal amber
    "primary_rgb": (255, 215, 0),
    "ass_primary": "&H0000D7FF",
    "ass_active": "&H002257FF",
    "watermark_color": "0xFFD700",
    "bgm": os.path.join(_ASSETS, "nathdwaradarshan", "music", "bgm_classical.mp3"),
    "sfx_dir": os.path.join(_ASSETS, "nathdwaradarshan", "sfx"),
    "images_dir": os.path.join(_ASSETS, "nathdwaradarshan", "images"),
    "bubble_ring": (255, 215, 0),
    "card_bg_top": (24, 12, 10),
    "card_bg_bottom": (8, 5, 6),
    "emph": {"₹", "Pichwai", "Shrinathji", "Mewar", "Rajasthan", "handcrafted",
             "gold", "authentic"},
    "voice": "en-US-ChristopherNeural",
    "rate": "+4%",
    "words_per_sec": 2.4,
    "pauses": {"comma": 0.0, "period": 0.18, "emph": 0.30},
}

KITS: Dict[str, Dict[str, Any]] = {
    "shivamtech": SHIVAMTECH,
    "nathdwaradarshan": NATHWARADARSHAN,
}

# Backward-compat aliases (AVCA --category tech|nathdwara etc.)
ALIASES = {"tech": "shivamtech", "nathdwara": "nathdwaradarshan",
           "shivam": "shivamtech", "nathdarshan": "nathdwaradarshan"}


def register_kit(kit: Dict[str, Any], tenant: str | None = None) -> Dict[str, Any]:
    """Register a custom/tenant kit (ABCA_V2 multi-tenant pattern)."""
    name = kit.get("name") or tenant
    if not name:
        raise ValueError("kit needs a name or tenant")
    kit = dict(kit)
    kit.setdefault("name", name)
    kit.setdefault("tenant", tenant or name)
    KITS[name] = kit
    return kit


def get(kit_name: str) -> Dict[str, Any]:
    """Resolve a brand kit by name/alias; unknown names fall back to shivamtech."""
    name = (kit_name or "").lower().strip()
    name = ALIASES.get(name, name)
    return KITS.get(name, SHIVAMTECH)


def list_brands() -> list[str]:
    return sorted(KITS)
