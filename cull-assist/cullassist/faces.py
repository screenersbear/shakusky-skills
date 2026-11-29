"""Finds faces (OpenCV's YuNet, good with small faces in big pictures) and measures how open
the eyes are (MediaPipe's face landmarks, run on a crop around each face)."""

import os

os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

import cv2  # noqa: E402
import mediapipe as mp  # noqa: E402
import numpy as np  # noqa: E402
from mediapipe.tasks.python import BaseOptions, vision  # noqa: E402

YUNET_MODEL = "face_detection_yunet_2023mar.onnx"
LANDMARK_MODEL = "face_landmarker.task"
LANDMARK_CROP_SIZE = 512

# MediaPipe face mesh points around each eye: two corners (p1, p4) and two pairs top/bottom.
RIGHT_EYE = (33, 160, 158, 133, 153, 144)
LEFT_EYE = (362, 385, 387, 263, 373, 380)


def eye_aspect_ratio(points):
    """(|p2-p6| + |p3-p5|) / (2 |p1-p4|): about 0.3 open, under about 0.15 closed."""
    p1, p2, p3, p4, p5, p6 = (np.asarray(p, dtype=float) for p in points)
    width = np.linalg.norm(p1 - p4)
    if width == 0:
        return None
    return float((np.linalg.norm(p2 - p6) + np.linalg.norm(p3 - p5)) / (2 * width))


def both_eyes_ratio(right_points, left_points):
    """One number per face. When the head is turned and one eye looks much narrower,
    only the wider (nearer) eye counts, since the far one gives unreliable numbers."""
    right, left = eye_aspect_ratio(right_points), eye_aspect_ratio(left_points)
    right_w = np.linalg.norm(np.subtract(right_points[0], right_points[3]))
    left_w = np.linalg.norm(np.subtract(left_points[0], left_points[3]))
    if None in (right, left):
        return right if left is None else left
    if min(right_w, left_w) < 0.6 * max(right_w, left_w):
        return right if right_w > left_w else left
    return (right + left) / 2


class FaceFinder:
    def __init__(self, models_dir, min_confidence, detect_size):
        self.detect_size = detect_size
        if hasattr(cv2, "utils") and hasattr(cv2.utils, "logging"):
            cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
        self.detector = cv2.FaceDetectorYN.create(
            str(models_dir / YUNET_MODEL), "", (320, 320), float(min_confidence), 0.3, 200)
        options = vision.FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(models_dir / LANDMARK_MODEL)), num_faces=3)
        self.landmarker = vision.FaceLandmarker.create_from_options(options)

    def find(self, rgb):
        """Faces in the picture, biggest first, in the picture's own pixel coordinates."""
        h, w = rgb.shape[:2]
        scale = min(1.0, self.detect_size / max(h, w))
        small = cv2.resize(rgb, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)
        self.detector.setInputSize((small.shape[1], small.shape[0]))
        _, found = self.detector.detect(cv2.cvtColor(small, cv2.COLOR_RGB2BGR))
        faces = []
        for row in (found if found is not None else []):
            v = [float(x) / scale for x in row[:14]]
            faces.append({
                "box": (v[0], v[1], v[2], v[3]),
                "right_eye": (v[4], v[5]),
                "left_eye": (v[6], v[7]),
                "score": float(row[14]),
            })
        faces.sort(key=lambda f: f["box"][2] * f["box"][3], reverse=True)
        return faces

    def eye_ratio(self, rgb, face):
        """Eye aspect ratio for one face, or None when the landmarks can't be found."""
        x, y, w, h = face["box"]
        x0, y0 = max(0, int(x - 0.6 * w)), max(0, int(y - 0.6 * h))
        x1, y1 = min(rgb.shape[1], int(x + 1.6 * w)), min(rgb.shape[0], int(y + 1.6 * h))
        piece = rgb[y0:y1, x0:x1]
        if piece.shape[0] < 20 or piece.shape[1] < 20:
            return None
        scale = min(1.0, LANDMARK_CROP_SIZE / max(piece.shape[:2]))
        if scale < 1:
            piece = cv2.resize(piece, (round(piece.shape[1] * scale), round(piece.shape[0] * scale)),
                               interpolation=cv2.INTER_AREA)
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(piece))
        result = self.landmarker.detect(image)
        if not result.face_landmarks:
            return None
        ph, pw = piece.shape[:2]
        # The crop can hold a neighbour's face too: use the one nearest the middle.
        marks = min(result.face_landmarks,
                    key=lambda m: (np.mean([p.x for p in m]) - 0.5) ** 2 + (np.mean([p.y for p in m]) - 0.5) ** 2)
        point = lambda i: (marks[i].x * pw, marks[i].y * ph)  # noqa: E731
        return both_eyes_ratio([point(i) for i in RIGHT_EYE], [point(i) for i in LEFT_EYE])
