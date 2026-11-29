"""Writes the CSV report: one row per shot, with every score and the reason for its verdict."""

import csv
from datetime import datetime

from .session import eyes_closed_on
from .tags import tag_for, TAG_NAMES

COLUMNS = [
    "file", "verdict", "reason", "colour_tag", "keywords", "eyes_closed", "burst", "burst_size",
    "only_keep_in_burst", "capture_time", "flash_fired", "iso", "shutter", "aperture", "stops_darker_than_flash_shots",
    "faces", "focus_judged_on", "eye_sharpness", "eye_sharpness_raw", "face_sharpness", "centre_sharpness",
    "eye_ratio", "average_brightness", "black_pct", "white_pct", "face_brightness", "face_white_pct", "folder",
]


def number(value, digits=1):
    return "" if value is None else round(value, digits)


def shutter_text(seconds):
    """1/160 for fast speeds, 0.3 for slow ones, as cameras show them."""
    if seconds is None or seconds <= 0:
        return ""
    return f"1/{round(1 / seconds)}" if seconds < 0.3 else f"{seconds:g}"


def row_for(shot):
    r, s = shot["result"], shot["scores"]
    judged_on = ""
    if s:
        judged_on = "eyes" if s.get("eye_sharpness") is not None else "centre"
    return {
        "file": shot["name"],
        "verdict": shot["verdict"],
        "reason": "; ".join(shot["reasons"]),
        "colour_tag": TAG_NAMES[tag_for(shot)],
        "keywords": "; ".join(f"Cull Assist > {k}" for k in shot.get("keywords", [])),
        "eyes_closed": eyes_closed_on(s),
        "burst": shot["burst"],
        "burst_size": shot["burst_size"] if shot["burst"] else "",
        "only_keep_in_burst": "yes" if shot.get("only_keep") else "",
        "capture_time": datetime.fromtimestamp(shot["time"]).isoformat(timespec="milliseconds") if shot["time"] else "",
        "flash_fired": {True: "yes", False: "no"}.get(shot["flash_fired"], ""),
        "iso": number(shot.get("iso"), 0),
        "shutter": shutter_text(shot.get("shutter")),
        "aperture": number(shot.get("aperture")),
        "stops_darker_than_flash_shots": number(shot.get("misfire_gap"), 2),
        "faces": len(r.get("faces") or []),
        "focus_judged_on": judged_on,
        "eye_sharpness": number(s.get("eye_sharpness"), 0),
        "eye_sharpness_raw": number(s.get("eye_sharpness_raw"), 0),
        "face_sharpness": number(s.get("face_sharpness"), 0),
        "centre_sharpness": number(r.get("centre_sharpness"), 0),
        "eye_ratio": number(s.get("subject_eye_ratio"), 3),
        "average_brightness": number(s.get("mean")),
        "black_pct": number(s.get("black_pct")),
        "white_pct": number(s.get("white_pct")),
        "face_brightness": number(s.get("face_mean")),
        "face_white_pct": number(s.get("face_white_pct")),
        "folder": str(shot["path"].parent),
    }


def write(shots, path):
    ordered = sorted(shots, key=lambda s: (s["time"] is None, s["time"] or 0, s["name"]))
    with open(path, "w", newline="", encoding="utf-8-sig") as f:  # -sig so Excel reads accents
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        for shot in ordered:
            writer.writerow(row_for(shot))
