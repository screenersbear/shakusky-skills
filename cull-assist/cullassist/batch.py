"""Measures every shot, using stored results where it can and several processes for the rest."""

import os
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from . import cache, worker
from .settings import measurement_signature

MODELS_DIR = Path.home() / "Library" / "Application Support" / "Cull Assist" / "models"


def worker_count(settings, jobs):
    wanted = settings.speed.workers or min(8, max(1, (os.cpu_count() or 4) - 2))
    return max(1, min(wanted, jobs))


def analyze_all(paths, metadata, settings, exiftool, progress=lambda done, total: None):
    """Returns {path string: measurements}. Each has "thumb", or "error" when it couldn't be read."""
    signature = measurement_signature(settings)
    results, jobs = {}, []
    for path in paths:
        name = str(path)
        if not Path(path).exists():
            results[name] = {"error": "File not found (is the drive connected?)"}
            continue
        key = cache.key_for(path, signature)
        stored = cache.load(key)
        if stored is not None:
            results[name] = dict(stored, thumb=str(cache.thumb_path(key)))
            continue
        meta = metadata.get(name, {})
        jobs.append({"path": name, "orientation": meta.get("orientation", 1),
                     "thumb": str(cache.thumb_path(key)), "key": key})

    if jobs:
        start_args = (exiftool, MODELS_DIR, settings.faces.min_confidence, settings.faces.detect_size)
        with ProcessPoolExecutor(worker_count(settings, len(jobs)), initializer=worker.start,
                                 initargs=start_args) as pool:
            futures = {pool.submit(worker.analyze, job): job for job in jobs}
            for done, future in enumerate(as_completed(futures), 1):
                job = futures[future]
                try:
                    result = future.result()
                except Exception as err:  # one bad file must not stop the whole session
                    result = {"error": f"Measuring failed ({err})"}
                if "error" not in result:
                    cache.save(job["key"], result)
                    result["thumb"] = job["thumb"]
                results[job["path"]] = result
                progress(done, len(jobs))
    return results
