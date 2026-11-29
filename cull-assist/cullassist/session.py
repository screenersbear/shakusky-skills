"""Puts the steps together: measure every shot, give it a verdict, group the bursts and decide
its keywords."""

from . import batch, bursts, classify, exif, misfires

EYES_CLOSED = "Eyes closed"  # keyword, shown in Capture One as Cull Assist > Eyes closed


def build_shots(paths, settings, exiftool, log=print):
    """Returns one dict per shot with its measurements, verdict, reasons, burst and keywords."""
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
            "only_keep": False,
        })
    misfires.darkness_gaps(shots, settings)
    for shot in shots:
        shot["verdict"], shot["reasons"], shot["scores"] = classify.classify(
            shot["result"], settings, shot["flash_fired"], shot["misfire_gap"])
    measured = [s for s in shots if s["verdict"] != classify.SKIPPED]
    bursts.mark_only_keep(bursts.group(measured, settings))
    for shot in shots:
        shot["keywords"] = keywords_for(shot)
    return shots


def keywords_for(shot):
    """The Cull Assist keywords a shot should have (without the "Cull Assist" parent)."""
    words = []
    if shot["scores"].get("eyes_closed"):
        words.append(EYES_CLOSED)
    if shot["burst"]:
        words.append(shot["burst"])
    return words


def eyes_closed_on(scores):
    """Whose eyes were closed, in words: "main face", "1 co-subject", "main face + 2 co-subjects"."""
    parts = ["main face"] if scores.get("main_eyes_closed") else []
    co = scores.get("co_subjects_eyes_closed") or 0
    if co:
        parts.append(f"{co} co-subject{'s' if co > 1 else ''}")
    return " + ".join(parts)


def counts(shots):
    """{"REJECT", "REVIEW", "KEEP", "SKIPPED": shots with that verdict, "GREEN": only keeps of
    their burst, "EYES": eyes closed, "BURSTS": bursts, "IN_BURSTS": shots in a burst}"""
    tally = {classify.REJECT: 0, classify.REVIEW: 0, classify.KEEP: 0, classify.SKIPPED: 0,
             "GREEN": 0, "EYES": 0, "IN_BURSTS": 0}
    bursts_seen = set()
    for shot in shots:
        tally[shot["verdict"]] += 1
        tally["GREEN"] += 1 if shot.get("only_keep") else 0
        tally["EYES"] += 1 if EYES_CLOSED in shot.get("keywords", []) else 0
        if shot["burst"]:
            tally["IN_BURSTS"] += 1
            bursts_seen.add(shot["burst"])
    tally["BURSTS"] = len(bursts_seen)
    return tally
