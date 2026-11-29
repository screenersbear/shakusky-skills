"""Measures one shot. Runs in several processes at once; each keeps its own ExifTool and models."""

import io

import cv2
import numpy as np
from PIL import Image

from . import measure
from .exif import PreviewReader
from .faces import FaceFinder

MAX_FACES_MEASURED = 6  # the biggest faces get eye sharpness, eye ratio and brightness
THUMB_SIZE = 480

ORIENTATION_FIXES = {
    2: Image.Transpose.FLIP_LEFT_RIGHT,
    3: Image.Transpose.ROTATE_180,
    4: Image.Transpose.FLIP_TOP_BOTTOM,
    5: Image.Transpose.TRANSPOSE,
    6: Image.Transpose.ROTATE_270,
    7: Image.Transpose.TRANSVERSE,
    8: Image.Transpose.ROTATE_90,
}

_reader = None
_finder = None


def start(exiftool, models_dir, min_confidence, detect_size):
    """Called once in each worker process."""
    global _reader, _finder
    cv2.setNumThreads(1)
    _reader = PreviewReader(exiftool)
    _finder = FaceFinder(models_dir, min_confidence, detect_size)


def open_preview(data, orientation):
    """Decode the preview at about half size (plenty for judging focus) and stand it upright."""
    image = Image.open(io.BytesIO(data))
    image.draft("RGB", (image.width // 2, image.height // 2))
    image = image.convert("RGB")
    fix = ORIENTATION_FIXES.get(orientation)
    return image.transpose(fix) if fix else image


def analyze(job):
    """job: {"path", "orientation", "thumb"} -> measurements (all independent of thresholds)."""
    data = _reader.read(job["path"])
    if not data:
        return {"error": "No preview JPEG inside this file"}
    try:
        image = open_preview(data, job["orientation"])
    except OSError as err:
        return {"error": f"Preview could not be read ({err})"}
    thumb = image.copy()
    thumb.thumbnail((THUMB_SIZE, THUMB_SIZE))
    thumb.save(job["thumb"], "JPEG", quality=82)
    return measure_image(image, _finder)


def measure_image(image, finder):
    rgb = np.asarray(image)
    gray = measure.to_gray(rgb)
    small = measure.shrink(gray, measure.SMALL_LONG_EDGE)
    height, width = gray.shape
    long_edge = max(height, width)
    faces = finder.find(rgb)

    result = {
        "width": width,
        "height": height,
        "histogram": measure.histogram(small),
        "centre_sharpness": round(measure.centre_weighted_sharpness(small), 2),
        "hash": format(measure.perceptual_hash(small), "016x"),
        "faces": [],
    }
    for i, face in enumerate(faces):
        entry = {
            "box": normalise(face["box"], width, height),
            "size": round(face["box"][2] / long_edge, 4),
            "score": round(face["score"], 3),
        }
        if i < MAX_FACES_MEASURED:
            # Every bigger face gets its own numbers: at a party the biggest face is often a
            # guest in the foreground, out of focus on purpose, while the subject is sharp.
            eye = measure.eye_sharpness(gray, face)
            whole = measure.region_sharpness(gray, face["box"], measure.FACE_CROP_MAX_WIDTH)
            pixels = measure.crop(gray, face["box"])
            ratio = finder.eye_ratio(rgb, face)
            entry.update({
                "eye_sharpness": None if eye is None else round(eye, 2),
                "face_sharpness": None if whole is None else round(whole, 2),
                "eye_ratio": None if ratio is None else round(ratio, 3),
                "histogram": None if pixels is None else measure.histogram(measure.shrink(pixels, 400)),
                "eye_boxes": [normalise(b, width, height) for b in measure.eye_boxes(face)],
            })
        result["faces"].append(entry)
    return result


def normalise(box, width, height):
    """Pixel box -> fractions of the picture, for drawing on thumbnails of any size."""
    x, y, w, h = box
    return [round(x / width, 4), round(y / height, 4), round(w / width, 4), round(h / height, 4)]
