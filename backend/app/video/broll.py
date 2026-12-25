"""app/video/broll.py — b-roll sourcing (ABCA_V2 fetch_broll.py port).

Pexels stock sourcing with quality verification (>=1600px wide), deterministic
query hashing for cache filenames, and owned-image fallback when no Pexels key
is configured (zero-key rule: pipeline proceeds with the user's own images).
"""

from __future__ import annotations

import hashlib
import json
import os
import urllib.parse
import urllib.request


MIN_W = 1600


def _search(api_key: str, query: str, per_page: int = 5) -> dict:
    url = ("https://api.pexels.com/v1/search?query=%s&per_page=%d&orientation=landscape"
           % (urllib.parse.quote(query), per_page))
    req = urllib.request.Request(url, headers={
        "Authorization": api_key,
        "User-Agent": "StudioForge-broll/1.0",
    })
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def _download(url: str, dest: str) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "StudioForge-broll/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read()
    if len(data) < 20_000:
        raise ValueError(f"suspiciously small download {len(data)}B")
    with open(dest, "wb") as f:
        f.write(data)


def _verify(path: str) -> tuple[int, int]:
    from PIL import Image
    im = Image.open(path)
    im.load()
    w, h = im.size
    if w < MIN_W:
        raise ValueError(f"too small {w}x{h}")
    return w, h


def cache_path(query: str, cache_dir: str) -> str:
    slug = int(hashlib.md5(query.encode()).hexdigest()[:5], 16)
    return os.path.join(cache_dir, f"q{slug:05d}.jpg")


def fetch_pexels_photo(query: str, dest: str, api_key: str) -> str:
    """Download the first candidate Pexels photo >= MIN_W wide. Raises on failure."""
    data = _search(api_key, query)
    photos = data.get("photos", [])
    if not photos:
        raise ValueError(f"no Pexels results for {query!r}")
    for p in photos:
        if p["width"] < MIN_W or p["height"] < MIN_W * 0.5:
            continue
        _download(p["src"]["large2x"], dest)
        _verify(dest)
        return dest
    raise ValueError(f"all Pexels candidates failed for {query!r}")


def resolve_broll(
    beat: dict,
    cache_dir: str,
    api_key: str = "",
) -> tuple[str, str]:
    """Resolve a beat's visual to a local image path.

    beat: {kind: 'owned'|'pexels'|'image', ref, images_dir?}
    Returns (image_path, kind). Pexels failures fall back to the first owned
    image when available so a missing key never blocks a render.
    """
    os.makedirs(cache_dir, exist_ok=True)
    kind = beat.get("kind", "image")
    ref = beat.get("ref", "")

    if kind == "pexels" and api_key:
        dest = cache_path(ref, cache_dir)
        if os.path.exists(dest):
            return dest, "pexels"
        try:
            fetch_pexels_photo(ref, dest, api_key)
            return dest, "pexels"
        except Exception:
            pass  # fall through to owned fallback

    if kind == "owned":
        src = os.path.join(beat.get("images_dir", ""), ref)
        if os.path.exists(src):
            return src, "owned"
        if os.path.exists(ref):
            return ref, "owned"
    if ref and os.path.exists(ref):
        return ref, kind
    raise ValueError(f"b-roll ref not resolvable: {beat!r}")
