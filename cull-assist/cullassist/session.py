"""Puts the steps together: measure every shot, give it a verdict, group the bursts and pick the
one to keep in each. Its mark in Capture One follows from these (tags.py)."""

from . import batch, bursts, classify, exif, misfires, tags


def build_shots(paths, settings, exiftool, log=print):
    """Returns one dict per shot with its measurements, verdict, reasons, burst and whether she would keep it."""
    log(f"Reading capture times for {len(paths)} shots")
    metadata = exif.read_metadata(exiftool, paths)

    step = max(1, len(paths) // 10)

    def progress(done, total):
        if done == total or done % step == 0:
            log(f"Measured {done} of {total} new shots")

    results = batch.analyze_all(paths, metadata, settings, exiftool, progress)
    shots = []
    for path in paths:
        meta = metadata.get(str(path), {})
        result = results[str(path)]
        shots.append({
            "path": path,
            "name": path.name,
            "time": meta.get("time"),
            "flash_fired": meta.get("flash_fired"),
            "iso": meta.get("iso"),
            "shutter": meta.get("shutter"),
            "aperture": meta.get("aperture"),
            "histogram": result.get("histogram"),
            "hash": result.get("hash"),
            "result": result,
            "burst": "",
            "burst_size": 1,
            "keep": False,
        })
    misfires.darkness_gaps(shots, settings)
    for shot in shots:
        shot["verdict"], shot["reasons"], shot["scores"] = classify.classify(
            shot["result"], settings, shot["flash_fired"], shot["misfire_gap"])
    measured = [s for s in shots if s["verdict"] != classify.SKIPPED]
    bursts.mark_keepers(bursts.group(measured, settings))
    return shots


def eyes_closed_on(scores):
    """Whose eyes were closed, in words: "main face", "1 co-subject", "main face + 2 co-subjects"."""
    parts = ["main face"] if scores.get("main_eyes_closed") else []
    co = scores.get("co_subjects_eyes_closed") or 0
    if co:
        parts.append(f"{co} co-subject{'s' if co > 1 else ''}")
    return " + ".join(parts)


def counts(shots):
    """{"REJECT", "REVIEW", "KEEP", "SKIPPED": shots with that verdict, "STAR": usable (1 star),
    "ORANGE", "PURPLE", "BLUE": shots with that mark, "EYES": eyes closed, "BURSTS": bursts,
    "IN_BURSTS": shots in a burst}"""
    tally = {classify.REJECT: 0, classify.REVIEW: 0, classify.KEEP: 0, classify.SKIPPED: 0,
             "STAR": 0, "ORANGE": 0, "PURPLE": 0, "BLUE": 0, "EYES": 0, "IN_BURSTS": 0}
    bursts_seen = set()
    for shot in shots:
        tally[shot["verdict"]] += 1
        mark = tags.mark_for(shot)
        if mark:
            tally["STAR" if mark == tags.ONE_STAR else mark.upper()] += 1
        tally["EYES"] += 1 if (shot.get("scores") or {}).get("eyes_closed") else 0
        if shot["burst"]:
            tally["IN_BURSTS"] += 1
            bursts_seen.add(shot["burst"])
    tally["BURSTS"] = len(bursts_seen)
    return tally
