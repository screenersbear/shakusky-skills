"""Groups near-duplicate shots (close in time and alike to look at) into bursts, and picks the one
shot of each burst she would keep (the rest are marked blue as near-duplicates). Which frame the
moment or the story lands in stays your call: the pick is only the technically best one."""

from .classify import KEEP, REVIEW
from .measure import hash_distance


def same_burst(a, b, settings):
    if a["time"] is None or b["time"] is None or not a.get("hash") or not b.get("hash"):
        return False
    close = abs(b["time"] - a["time"]) <= settings.bursts.max_gap_seconds
    alike = hash_distance(int(a["hash"], 16), int(b["hash"], 16)) <= settings.bursts.max_hash_distance
    return close and alike


def group(shots, settings):
    """shots: dicts with "name", "time", "hash". Sets shot["burst"] ("Burst 01"... in time order for
    groups of two or more, "" for singles) and shot["burst_size"]. Returns the groups as lists."""
    ordered = sorted(shots, key=lambda s: (s["time"] is None, s["time"] or 0, s["name"]))
    groups, current = [], []
    for shot in ordered:
        if current and same_burst(current[-1], shot, settings):
            current.append(shot)
        else:
            if current:
                groups.append(current)
            current = [shot]
    if current:
        groups.append(current)
    bursts = [g for g in groups if len(g) > 1]
    width = max(2, len(str(len(bursts))))  # same width for every number, so they sort in order
    for shot in ordered:
        shot["burst"], shot["burst_size"] = "", 1
    for number, members in enumerate(bursts, 1):
        for shot in members:
            shot["burst"], shot["burst_size"] = f"Burst {number:0{width}d}", len(members)
    return bursts


def sharpness(shot):
    """How sharp a shot is where it was judged: the eyes, or the centre when there is no face."""
    s = shot.get("scores") or {}
    eye = s.get("eye_sharpness")
    return eye if eye is not None else (s.get("focus_score") or 0)


def mark_keepers(groups):
    """Sets shot["keep"] on the shot of each burst she would keep: not a reject, eyes open, a KEEP
    before a REVIEW, then the sharpest, then by name. A burst where nothing is usable keeps none."""
    for members in groups:
        usable = [s for s in members if s["verdict"] in (KEEP, REVIEW) and not (s.get("scores") or {}).get("eyes_closed")]
        usable.sort(key=lambda s: (s["verdict"] != KEEP, -sharpness(s), s["name"]))
        for shot in members:
            shot["keep"] = bool(usable) and shot is usable[0]
