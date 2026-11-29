"""Finds the photos to check: a folder, a list from Capture One, and the sample picker."""

import math
from pathlib import Path

RAW_EXTENSIONS = {".cr2", ".cr3", ".nef", ".arw", ".raf", ".orf", ".rw2", ".dng"}
JPEG_EXTENSIONS = {".jpg", ".jpeg"}


def is_photo(path):
    path = Path(path)
    if path.name.startswith("._"):  # macOS side files on ExFAT drives, not photos
        return False
    return path.suffix.lower() in RAW_EXTENSIONS | JPEG_EXTENSIONS


def is_jpeg(path):
    return Path(path).suffix.lower() in JPEG_EXTENSIONS


def from_folder(folder):
    """Every photo directly inside the folder (not in subfolders), sorted by name."""
    folder = Path(folder)
    return sorted((p for p in folder.iterdir() if p.is_file() and is_photo(p)), key=lambda p: p.name)


def from_list(list_file):
    """One path per line, as written by the Capture One script. Keeps order, drops repeats."""
    seen, paths = set(), []
    for line in Path(list_file).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and line not in seen and is_photo(line):
            seen.add(line)
            paths.append(Path(line))
    return paths


def pick_sample(paths, size, runs):
    """Pick `size` shots as `runs` stretches of back-to-back shots spread across the session,
    so bursts stay whole and every part of the shoot is represented."""
    paths = sorted(paths, key=lambda p: (p.name, str(p)))
    if len(paths) <= size:
        return paths
    runs = max(1, min(runs, size))
    run_length = math.ceil(size / runs)
    last_start = len(paths) - run_length
    picked = []
    for i in range(runs):
        start = round(i * last_start / (runs - 1)) if runs > 1 else 0
        picked.extend(paths[start:start + run_length])
    unique = list(dict.fromkeys(picked))
    return unique[:size]
