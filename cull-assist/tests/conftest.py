"""Shared test helpers: default settings and small fake measurements."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cullassist import settings as settings_module  # noqa: E402


@pytest.fixture
def config():
    loaded, warnings = settings_module.load(settings_module.DEFAULTS_FILE)
    assert warnings == []
    return loaded


def histogram(mean=120, black_pct=0.0, white_pct=0.0, total=10000):
    """256 counts with the given share of black (0) and white (255) pixels, the rest at `mean`."""
    counts = [0] * 256
    black, white = round(total * black_pct / 100), round(total * white_pct / 100)
    counts[0], counts[255] = black, white
    counts[mean] += total - black - white
    return counts


def face(size=0.1, eye=800.0, ratio=0.3, brightness=120, box=(0.4, 0.3, 0.1, 0.15)):
    return {
        "box": list(box), "size": size, "score": 0.9, "eye_sharpness": eye, "face_sharpness": 90.0,
        "eye_ratio": ratio, "histogram": histogram(brightness),
        "eye_boxes": [[0.41, 0.33, 0.03, 0.02], [0.46, 0.33, 0.03, 0.02]],
    }


def result(mean=120, black_pct=0.0, white_pct=0.0, centre=500.0, faces=(), hash_hex="0" * 16):
    return {"width": 3360, "height": 2240, "histogram": histogram(mean, black_pct, white_pct),
            "centre_sharpness": centre, "hash": hash_hex, "faces": list(faces)}


def shot(name, verdict="KEEP", time=0.0, hash_hex="0" * 16, eye=800.0, centre=500.0, path=None):
    return {"name": name, "path": Path(path or f"/photos/{name}"), "time": time, "hash": hash_hex,
            "verdict": verdict, "reasons": [], "only_keep": False, "burst": "", "burst_size": 1, "keywords": [],
            "flash_fired": True, "iso": 800, "shutter": 0.00625, "aperture": 2.8, "misfire_gap": None,
            "result": result(centre=centre, faces=[face(eye=eye)] if eye is not None else []),
            "scores": {"eye_sharpness": eye, "subject": 0 if eye is not None else None, "mean": 120,
                       "black_pct": 0, "white_pct": 0, "subject_eye_ratio": 0.3, "eyes_closed": False}}
