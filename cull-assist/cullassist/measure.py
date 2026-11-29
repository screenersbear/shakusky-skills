"""Picture measurements: sharpness, brightness histograms and the perceptual hash."""

import cv2
import numpy as np

EYE_CROP_MAX_WIDTH = 160    # eye areas are shrunk to this width so big and small faces compare
FACE_CROP_MAX_WIDTH = 256
SMALL_LONG_EDGE = 1200      # working size for exposure, centre sharpness and the hash


def to_gray(rgb):
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)


def shrink(image, long_edge):
    """Scale down so the long side is at most `long_edge`. Never scales up."""
    h, w = image.shape[:2]
    scale = long_edge / max(h, w)
    if scale >= 1:
        return image
    return cv2.resize(image, (max(1, round(w * scale)), max(1, round(h * scale))), interpolation=cv2.INTER_AREA)


def laplacian_variance(gray):
    return float(cv2.Laplacian(gray, cv2.CV_64F, ksize=3).var())


def crop(gray, box):
    """Cut out box (x, y, w, h), clipped to the picture. None if too small to measure."""
    x, y, w, h = box
    x0, y0 = max(0, int(round(x))), max(0, int(round(y)))
    x1, y1 = min(gray.shape[1], int(round(x + w))), min(gray.shape[0], int(round(y + h)))
    if x1 - x0 < 8 or y1 - y0 < 6:
        return None
    return gray[y0:y1, x0:x1]


def region_sharpness(gray, box, max_width):
    piece = crop(gray, box)
    if piece is None:
        return None
    if piece.shape[1] > max_width:
        scale = max_width / piece.shape[1]
        piece = cv2.resize(piece, (max_width, max(6, round(piece.shape[0] * scale))), interpolation=cv2.INTER_AREA)
    return laplacian_variance(piece)


def eye_boxes(face):
    """Boxes around both eyes, from the face finder's eye points."""
    (rx, ry), (lx, ly) = face["right_eye"], face["left_eye"]
    gap = float(np.hypot(lx - rx, ly - ry))
    size = max(gap, 0.35 * face["box"][2])  # turned heads bring the eyes close together
    w, h = 0.6 * size, 0.4 * size
    return [(ex - w / 2, ey - h / 2, w, h) for ex, ey in ((rx, ry), (lx, ly))]


def eye_sharpness(gray, face):
    """Sharpness of the sharper eye, so a soft far eye at f/1.4 is not held against the shot."""
    values = [region_sharpness(gray, b, EYE_CROP_MAX_WIDTH) for b in eye_boxes(face)]
    values = [v for v in values if v is not None]
    return max(values) if values else None


def centre_weighted_sharpness(small_gray, cols=8, rows=6):
    """Sharpest tile, with tiles near the middle counting more than tiles near the edges."""
    h, w = small_gray.shape
    best = 0.0
    for r in range(rows):
        for c in range(cols):
            tile = small_gray[r * h // rows:(r + 1) * h // rows, c * w // cols:(c + 1) * w // cols]
            dx = (c + 0.5) / cols - 0.5
            dy = (r + 0.5) / rows - 0.5
            weight = float(np.exp(-(dx * dx + dy * dy) / (2 * 0.3 * 0.3)))
            best = max(best, laplacian_variance(tile) * weight)
    return best


def histogram(gray):
    """256 pixel counts, one per brightness level."""
    return np.bincount(gray.ravel(), minlength=256).astype(int).tolist()


def clipped_pct(hist, black_level, white_level):
    """(% at or below black_level, % at or above white_level, average brightness)."""
    counts = np.asarray(hist, dtype=float)
    total = counts.sum()
    if total == 0:
        return 0.0, 0.0, 0.0
    black = counts[: black_level + 1].sum() / total * 100
    white = counts[white_level:].sum() / total * 100
    mean = float((counts * np.arange(256)).sum() / total)
    return float(black), float(white), mean


def perceptual_hash(small_gray):
    """64-bit DCT hash: shots that look alike get hashes that differ in few bits."""
    tiny = cv2.resize(small_gray, (32, 32), interpolation=cv2.INTER_AREA).astype(np.float32)
    low = cv2.dct(tiny)[:8, :8].ravel()
    median = np.median(low[1:])
    bits = 0
    for value in low:
        bits = (bits << 1) | int(value > median)
    return bits


def hash_distance(a, b):
    return bin(int(a) ^ int(b)).count("1")
