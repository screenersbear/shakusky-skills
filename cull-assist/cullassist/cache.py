"""Stores each shot's measurements and thumbnail, so re-runs after changing thresholds are quick.
A shot is measured again when its file, the measuring code or the [faces] settings change."""

import hashlib
import json
import os
from pathlib import Path

CACHE_DIR = Path.home() / "Library" / "Caches" / "Cull Assist"
ANALYSIS_VERSION = 3  # raise this when a measurement changes, so stored results are redone


def key_for(path, signature):
    stat = Path(path).stat()
    raw = f"{path}|{stat.st_size}|{stat.st_mtime_ns}|{ANALYSIS_VERSION}|{signature}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def result_path(key):
    return CACHE_DIR / "results" / key[:2] / f"{key}.json"


def thumb_path(key):
    path = CACHE_DIR / "thumbs" / key[:2] / f"{key}.jpg"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def load(key):
    """Stored measurements, or None when missing (or when the thumbnail was cleared away)."""
    path = result_path(key)
    if not path.exists() or not thumb_path(key).exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def save(key, result):
    path = result_path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(result), encoding="utf-8")
    os.replace(temp, path)
