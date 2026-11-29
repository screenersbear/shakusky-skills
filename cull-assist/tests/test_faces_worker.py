import io

import numpy as np
from PIL import Image

from cullassist import faces, worker

OPEN_EYE = [(0, 0), (3, -1.5), (7, -1.5), (10, 0), (7, 1.5), (3, 1.5)]
CLOSED_EYE = [(0, 0), (3, -0.2), (7, -0.2), (10, 0), (7, 0.2), (3, 0.2)]


def test_eye_aspect_ratio():
    assert round(faces.eye_aspect_ratio(OPEN_EYE), 2) == 0.30
    assert round(faces.eye_aspect_ratio(CLOSED_EYE), 2) == 0.04
    assert faces.eye_aspect_ratio([(1, 1)] * 6) is None


def test_turned_heads_use_the_nearer_wider_eye():
    narrow_closed = [(x * 0.3, y) for x, y in CLOSED_EYE]
    assert faces.both_eyes_ratio(OPEN_EYE, narrow_closed) == faces.eye_aspect_ratio(OPEN_EYE)
    assert faces.both_eyes_ratio(narrow_closed, OPEN_EYE) == faces.eye_aspect_ratio(OPEN_EYE)
    assert round(faces.both_eyes_ratio(OPEN_EYE, CLOSED_EYE), 2) == 0.17
    assert faces.both_eyes_ratio([(1, 1)] * 6, OPEN_EYE) == faces.eye_aspect_ratio(OPEN_EYE)


class StubFinder:
    """Stands in for the face models: one face in the middle with given eye openness."""

    def find(self, rgb):
        h, w = rgb.shape[:2]
        return [{"box": (w * 0.4, h * 0.3, w * 0.2, h * 0.3), "right_eye": (w * 0.45, h * 0.4),
                 "left_eye": (w * 0.55, h * 0.4), "score": 0.93}]

    def eye_ratio(self, rgb, face):
        return 0.28


def test_measure_image_records_everything_the_verdict_needs():
    rng = np.random.default_rng(1)
    image = Image.fromarray(rng.integers(0, 255, (300, 450, 3), dtype=np.uint8))
    result = worker.measure_image(image, StubFinder())
    assert (result["width"], result["height"]) == (450, 300) and len(result["histogram"]) == 256
    assert len(result["hash"]) == 16 and result["centre_sharpness"] > 0
    face = result["faces"][0]
    assert face["box"] == [0.4, 0.3, 0.2, 0.3] and face["eye_ratio"] == 0.28
    assert face["eye_sharpness"] > 0 and face["face_sharpness"] > 0 and len(face["eye_boxes"]) == 2


def test_previews_are_stood_upright_and_decoded_at_half_size():
    buffer = io.BytesIO()
    Image.new("RGB", (400, 200), "white").save(buffer, "JPEG")
    assert worker.open_preview(buffer.getvalue(), 1).size == (200, 100)
    assert worker.open_preview(buffer.getvalue(), 6).size == (100, 200)
    assert worker.normalise((10, 20, 30, 40), 100, 200) == [0.1, 0.1, 0.3, 0.2]


def test_analyze_writes_a_thumbnail_and_reports_unreadable_files(tmp_path, monkeypatch):
    buffer = io.BytesIO()
    Image.new("RGB", (1200, 800), "gray").save(buffer, "JPEG")

    class Reader:
        def read(self, path):
            return {"good": buffer.getvalue(), "broken": b"\xff\xd8 not really"}.get(path)

    monkeypatch.setattr(worker, "_reader", Reader())
    monkeypatch.setattr(worker, "_finder", StubFinder())
    thumb = tmp_path / "t.jpg"
    assert "faces" in worker.analyze({"path": "good", "orientation": 1, "thumb": str(thumb)})
    assert max(Image.open(thumb).size) == worker.THUMB_SIZE
    assert "error" in worker.analyze({"path": "none", "orientation": 1, "thumb": str(thumb)})
    assert "error" in worker.analyze({"path": "broken", "orientation": 1, "thumb": str(thumb)})
