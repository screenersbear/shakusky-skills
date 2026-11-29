"""End to end with the real ExifTool and face models, on generated pictures (no faces in them)."""

import numpy as np
import pytest
from PIL import Image

from cullassist import batch, cache, exif, session
from cullassist.faces import FaceFinder

needs_models = pytest.mark.skipif(not (batch.MODELS_DIR / "face_landmarker.task").exists(),
                                  reason="face models not installed (run install.sh)")


def picture(path, mean, texture):
    rng = np.random.default_rng(int(mean))
    pixels = np.clip(mean + rng.normal(0, texture, (400, 600, 3)), 0, 255).astype(np.uint8)
    Image.fromarray(pixels).save(path, quality=92)
    return path


@needs_models
def test_face_finder_finds_nothing_in_noise_and_gives_up_on_tiny_crops():
    finder = FaceFinder(batch.MODELS_DIR, 0.75, 800)
    gray = np.full((400, 600, 3), 128, np.uint8)
    assert finder.find(gray) == []
    assert finder.eye_ratio(gray, {"box": (10, 10, 5, 5)}) is None
    assert finder.eye_ratio(gray, {"box": (100, 100, 200, 200)}) is None


@needs_models
def test_build_shots_measures_judges_and_reuses_stored_results(tmp_path, monkeypatch, config):
    monkeypatch.setattr(cache, "CACHE_DIR", tmp_path / "cache")
    paths = [picture(tmp_path / "busy.jpg", 120, 60), picture(tmp_path / "black.jpg", 3, 2), tmp_path / "gone.jpg"]
    lines = []
    shots = session.build_shots(paths, config, exif.find_exiftool(), lines.append)
    verdicts = {s["name"]: s["verdict"] for s in shots}
    assert verdicts == {"busy.jpg": "KEEP", "black.jpg": "REJECT", "gone.jpg": "SKIPPED"}
    assert any(line.startswith("Measured 2 of 2") for line in lines)
    again = session.build_shots(paths, config, exif.find_exiftool(), lines.append)
    assert [s["result"].get("hash") for s in again] == [s["result"].get("hash") for s in shots]
    assert lines.count("Measured 2 of 2 new shots") == 1  # second time nothing was measured
