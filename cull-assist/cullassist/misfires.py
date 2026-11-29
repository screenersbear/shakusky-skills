"""Spots flash misfires by comparing a shot with the flash shots taken around it.

A misfire isn't always near-black: with a slow shutter the room light still shows, only the
flash is missing. So each shot is compared with the nearest shot before it and after it that
had the flash fire, at the same ISO, shutter speed and aperture, a few seconds apart."""

import math

import numpy as np

_LEVELS = np.arange(256) / 255.0
# The preview JPEG stores brightness on a curve; this undoes it so that twice the light reads
# as twice the number, and differences come out in stops.
LINEAR = np.where(_LEVELS <= 0.04045, _LEVELS / 12.92, ((_LEVELS + 0.055) / 1.055) ** 2.4)


def linear_brightness(hist):
    counts = np.asarray(hist, dtype=float)
    total = counts.sum()
    return float((counts * LINEAR).sum() / total) if total else 0.0


def exposure(shot):
    """(ISO, shutter, aperture), or None when any of them is missing."""
    values = (shot.get("iso"), shot.get("shutter"), shot.get("aperture"))
    return values if None not in values else None


def stops_darker(shot, neighbour):
    mine = max(shot["light"], 1e-6)
    return math.log2(max(neighbour["light"], 1e-6) / mine)


def darkness_gaps(shots, settings):
    """Sets shot["misfire_gap"]: how many stops darker the shot is than the flash shots around it
    (the nearer one before and after, whichever is darker), or None when there's nothing to compare
    with. shots: dicts with "time", "iso", "shutter", "aperture", "flash_fired" and "histogram"."""
    window = settings.misfires.window_seconds
    usable = []
    for shot in shots:
        shot["misfire_gap"] = None
        if shot.get("time") is not None and shot.get("histogram") and exposure(shot):
            shot["light"] = linear_brightness(shot["histogram"])
            usable.append(shot)
    usable.sort(key=lambda s: s["time"])
    for i, shot in enumerate(usable):
        before = nearest_flash(usable, i, -1, window)
        after = nearest_flash(usable, i, 1, window)
        gaps = [stops_darker(shot, n) for n in (before, after) if n is not None]
        shot["misfire_gap"] = min(gaps) if gaps else None


def nearest_flash(ordered, i, step, window):
    shot = ordered[i]
    j = i + step
    while 0 <= j < len(ordered) and abs(ordered[j]["time"] - shot["time"]) <= window:
        other = ordered[j]
        if other.get("flash_fired") and exposure(other) == exposure(shot):
            return other
        j += step
    return None


def is_misfire(gap, flash_fired, settings):
    """True when the shot is dark enough next to its flash-lit neighbours to call it a misfire.
    When the camera also recorded that this shot's flash didn't fire, a smaller gap is enough."""
    if gap is None:
        return False
    m = settings.misfires
    return gap >= m.gap_stops or (flash_fired is False and gap >= m.gap_stops_no_flash)
