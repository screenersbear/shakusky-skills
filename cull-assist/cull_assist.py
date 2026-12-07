"""Cull Assist: flags shots for culling. It only reads photos; it never moves, renames or deletes them.

    cull_assist.py FOLDER              check every photo in a folder (e.g. a session's Capture folder)
    cull_assist.py FOLDER --sample     check 100 shots and open a contact sheet, for tuning settings
    cull_assist.py --files-from LIST   check the paths in a text file, one per line

Writes a report folder in ~/Pictures/Cull Assist/Reports with report.csv, the AppleScript that sets
Capture One marks (1 stars, orange, purple, blue; never red or yellow), and contact_sheet.html. Thresholds live in ~/Pictures/Cull Assist/settings.toml.
"""

import argparse
import os
import re
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

from cullassist import contact_sheet, exif, files, macos, report_csv, session, settings, tags

REPORTS_DIR = settings.USER_DIR / "Reports"
LOG_FILE = Path.home() / "Library" / "Logs" / "Cull Assist.log"


def parse_args(argv):
    p = argparse.ArgumentParser(description="Flags shots for culling. Never moves, renames or deletes photos.")
    p.add_argument("folder", nargs="?", help="folder of photos (not searched into subfolders)")
    p.add_argument("--files-from", help="text file with one photo path per line")
    p.add_argument("--sample", action="store_true", help="check a sample (size set in settings) and open the contact sheet")
    p.add_argument("--settings", help="settings file (default ~/Pictures/Cull Assist/settings.toml)")
    p.add_argument("--name", help="name for the report folder")
    p.add_argument("--collection-id", default="", help="Capture One collection to tag (from the Scripts menu)")
    p.add_argument("--apply-tags", action="store_true", help="set the marks in Capture One when done: 1 stars and orange, purple, blue")
    p.add_argument("--notify", action="store_true", help="show a popup with the counts when done")
    p.add_argument("--open", action="store_true", help="open the contact sheet when done")
    p.add_argument("--log-to-file", action="store_true",
                   help="write everything it says to the log file, not to whoever started it (Mother, at night)")
    p.add_argument("--no-open", action="store_true", help=argparse.SUPPRESS)  # for tests
    args = p.parse_args(argv)
    if bool(args.folder) == bool(args.files_from):
        p.error("give a folder or --files-from, not both")
    return args


def report_folder(name, sample):
    safe = re.sub(r'[/:\\]+', "-", name).strip() or "Session"
    folder = REPORTS_DIR / f"{safe} {datetime.now():%Y-%m-%d %H%M}{' sample' if sample else ''}"
    n = 2
    while folder.exists():
        folder = folder.with_name(f"{folder.name} ({n})")
        n += 1
    folder.mkdir(parents=True)
    return folder


def log(message):
    print(f"{datetime.now():%H:%M:%S} {message}", flush=True)


def run(args):
    started = time.time()
    settings_path = Path(args.settings) if args.settings else settings.ensure_user_settings()
    config, warnings = settings.load(settings_path)
    for warning in warnings:
        log(f"Settings: {warning}")

    if args.files_from:
        paths = files.from_list(args.files_from)
        name = args.name or "Capture One selection"
    else:
        folder = Path(args.folder).expanduser().resolve()
        paths = files.from_folder(folder)
        name = args.name or f"{folder.parent.name} {folder.name}"
    total = len(paths)
    if args.sample:
        paths = files.pick_sample(paths, config.sample.size, config.sample.runs)
    if not paths:
        raise RuntimeError("No photos found to check")

    log(f"Checking {len(paths):,} of {total:,} shots{' (sample)' if args.sample else ''}")
    shots = session.build_shots(paths, config, exif.find_exiftool(), log)
    tally = session.counts(shots)

    out = report_folder(name, args.sample)
    report_csv.write(shots, out / "report.csv")
    script = tags.write_script(shots, args.collection_id, out / "Apply marks.applescript")
    subtitle = (f"{'Sample of ' if args.sample else ''}{len(shots):,} of {total:,} shots · "
                f"{datetime.now():%d %b %Y, %H:%M}")
    sheet = contact_sheet.write(shots, config, settings_path, name, subtitle, out)
    log(f"Report: {out}")

    notes = []
    if tally["SKIPPED"]:
        notes.append(f"{tally['SKIPPED']} couldn't be read.")
    if args.apply_tags:
        log("Setting the marks in Capture One")
        done = tags.apply(script, shots)
        notes.append(f"1 star on {done['stars']:,} shots; colour changed on {done['set'] + done['cleared']:,}.")
        if done["keywords_removed"]:
            notes.append(f"{done['keywords_removed']:,} old Cull Assist keywords taken off.")
        if done["left"]:
            notes.append(f"{done['left']} kept your own colour.")
        if done["matched"] == 0:
            notes.append("No matching shots were in the collection.")
    seconds = time.time() - started
    log(f"{len(shots):,} shots: {tally['STAR']:,} 1 star, {tally['ORANGE']:,} orange, {tally['PURPLE']:,} purple, "
        f"{tally['BLUE']:,} blue, {tally['EYES']:,} eyes closed, {tally['BURSTS']:,} bursts. {' '.join(notes)} ({seconds:.0f} s)")
    if (args.open or args.sample) and not args.no_open:
        macos.open_file(sheet)
    if args.notify:
        message = "\n".join([name, ""] + colour_key(tally) + [""] + notes + [f"Took {how_long(seconds)}."])
        if args.sample:
            macos.popup(f"Cull Assist sample is ready: {len(shots):,} shots", message)
        else:
            macos.popup(f"Cull Assist is done: {len(shots):,} shots", message, "Open Contact Sheet", sheet)
    return 0


def colour_key(tally):
    """The counts with what each mark means, for the popup (his rating guide: never red or yellow)."""
    return [
        f"1 star {tally['STAR']:,}: usable, as in your first cull. Only where there were no stars.",
        f"Orange {tally['ORANGE']:,}: maybe. Borderline focus or a badly lit face.",
        f"Purple {tally['PURPLE']:,}: misfire. Missed focus, flash misfire, blown out or eyes closed.",
        f"Blue {tally['BLUE']:,}: a near-duplicate; the one to keep in each of {tally['BURSTS']:,} bursts has the star.",
        "",
        "Your stars and your red and yellow are never changed.",
    ]


def how_long(seconds):
    if seconds < 90:
        return f"{seconds:.0f} seconds"
    return f"{seconds / 60:.0f} minutes"


def to_log(path, dup2=os.dup2):
    """Sends this run's output (and anything it starts) to the log, as the Capture One launcher's nohup does, so it
    runs on when whoever started it goes away."""
    path.parent.mkdir(parents=True, exist_ok=True)
    out = open(path, "a", encoding="utf-8")
    sys.stdout.flush()
    sys.stderr.flush()
    dup2(out.fileno(), 1)
    dup2(out.fileno(), 2)
    return out


def main(argv=None):
    args = parse_args(argv if argv is not None else sys.argv[1:])
    if args.log_to_file:
        to_log(LOG_FILE)
    if not macos.take_lock():
        if args.notify:
            macos.popup("Cull Assist is already running", "Another check is still going. Try again when its popup appears.")
        log("A check is already running")
        return 1
    try:
        return run(args)
    except Exception as err:  # report every failure, especially when running in the background
        traceback.print_exc()
        if args.notify:
            macos.popup("Cull Assist stopped", f"{err}\n\nThe log has the details.", "Open Log", LOG_FILE)
        return 1
    finally:
        macos.release_lock()


if __name__ == "__main__":
    sys.exit(main())
