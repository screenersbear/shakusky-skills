"""Groups near-duplicate shots (close in time and alike to look at) into bursts. Choosing between
the usable shots of a burst is left to you; a burst's only KEEP is marked so it can go green."""

from .classify import KEEP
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


def mark_only_keep(groups):
    """Sets shot["only_keep"] on the one KEEP in a burst where every other shot is flagged."""
    for members in groups:
        keeps = [s for s in members if s["verdict"] == KEEP]
        for shot in members:
            shot["only_keep"] = len(keeps) == 1 and shot is keeps[0]
