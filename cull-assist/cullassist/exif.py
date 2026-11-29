"""Talks to ExifTool: capture times and orientation for all shots, and each RAW's embedded
preview JPEG. The RAW data itself is never decoded."""

import json
import os
import shutil
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path

from .files import is_jpeg

SUPPORT_DIR = Path.home() / "Library" / "Application Support" / "Cull Assist"
PREVIEW_TAGS = ("PreviewImage", "JpgFromRaw", "OtherImage")
MIN_PREVIEW_BYTES = 100_000  # smaller previews are thumbnails, too small to judge focus


def find_exiftool():
    candidates = [
        SUPPORT_DIR / "tools" / "exiftool" / "exiftool",
        shutil.which("exiftool"),
        "/opt/homebrew/bin/exiftool",
        "/usr/local/bin/exiftool",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return str(candidate)
    raise FileNotFoundError("ExifTool not found. Run install.sh in the Cull Assist folder.")


def parse_time(text):
    """'2026:11:14 19:32:37.53-05:00' (or without fraction or zone) -> seconds since 1970."""
    if not text or not isinstance(text, str):
        return None
    text = text.strip()
    for fmt in ("%Y:%m:%d %H:%M:%S.%f%z", "%Y:%m:%d %H:%M:%S%z", "%Y:%m:%d %H:%M:%S.%f", "%Y:%m:%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).timestamp()
        except ValueError:
            continue
    return None


def read_metadata(exiftool, paths):
    """One ExifTool call for every shot. Returns {path: {"time", "orientation", "flash_fired",
    "iso", "shutter", "aperture"}}."""
    if not paths:
        return {}
    args = ["-json", "-n", "-fast2", "-charset", "filename=utf8", "-Orientation",
            "-SubSecDateTimeOriginal", "-DateTimeOriginal", "-SubSecTimeOriginal", "-Flash",
            "-ISO", "-ExposureTime", "-FNumber"]
    with tempfile.NamedTemporaryFile("w", suffix=".args", delete=False, encoding="utf-8") as f:
        f.write("\n".join(args + [str(p) for p in paths]) + "\n")
        arg_file = f.name
    try:
        out = subprocess.run([exiftool, "-@", arg_file], capture_output=True, check=False).stdout
    finally:
        os.unlink(arg_file)
    rows = json.loads(out.decode("utf-8")) if out.strip() else []
    return {row["SourceFile"]: metadata_from_row(row) for row in rows}


def metadata_from_row(row):
    time = parse_time(row.get("SubSecDateTimeOriginal"))
    if time is None:
        time = parse_time(row.get("DateTimeOriginal"))
        sub = str(row.get("SubSecTimeOriginal", "")).strip()
        if time is not None and sub.isdigit():
            time += int(sub) / (10 ** len(sub))
    orientation = row.get("Orientation")
    flash = row.get("Flash")
    return {
        "time": time,
        "orientation": orientation if isinstance(orientation, int) else 1,
        "flash_fired": bool(flash & 1) if isinstance(flash, int) else None,  # bit 0 = fired
        "iso": number(row.get("ISO")),
        "shutter": number(row.get("ExposureTime")),
        "aperture": number(row.get("FNumber")),
    }


def number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


class PreviewReader:
    """Keeps one ExifTool running (its -stay_open mode) so each preview costs no start-up time."""

    def __init__(self, exiftool):
        self.proc = subprocess.Popen(
            [exiftool, "-stay_open", "True", "-@", "-"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.count = 0

    def run(self, args):
        self.count += 1
        marker = f"{{ready{self.count}}}\n".encode()
        self.proc.stdin.write(("\n".join(args) + f"\n-execute{self.count}\n").encode("utf-8"))
        self.proc.stdin.flush()
        buffer = bytearray()
        fd = self.proc.stdout.fileno()
        while not buffer.endswith(marker):
            chunk = os.read(fd, 1 << 20)
            if not chunk:
                raise RuntimeError("ExifTool stopped unexpectedly")
            buffer += chunk
        return bytes(buffer[: -len(marker)])

    def read(self, path):
        """The biggest usable embedded JPEG, or None."""
        if is_jpeg(path):
            return Path(path).read_bytes()
        best = None
        for tag in PREVIEW_TAGS:
            data = self.run(["-b", f"-{tag}", "-charset", "filename=utf8", str(path)])
            if data.startswith(b"\xff\xd8") and (best is None or len(data) > len(best)):
                best = data
                if len(data) >= MIN_PREVIEW_BYTES:
                    break
        return best

    def close(self):
        try:
            self.proc.stdin.write(b"-stay_open\nFalse\n")
            self.proc.stdin.flush()
            self.proc.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            self.proc.kill()
