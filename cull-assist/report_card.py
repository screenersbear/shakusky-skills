"""Cull Assist's report card: once you have rated a session, how her marks held up against your stars.

    report_card.py                     grade every rated session, write the review, hand Mother what changed
    report_card.py --reports DIR       another Reports folder (default ~/Pictures/Cull Assist/Reports)
    report_card.py kinds               what it hands Mother, with each switch
    report_card.py switch KIND on|off
    report_card.py auto on|off         let it tune your settings file on its own (on to start)
    report_card.py undo                put the settings file back as it was before its last change

Reads only: Cull Assist's reports and what Notes for Mother last saw in Capture One. It changes no star, tag or
photo. The review goes to ~/Pictures/Cull Assist/Report card.md (no file or session names in it), and a
report-card.csv beside each report lists the frames, with names, for you.
After a newly rated session it may move a settings line a small step toward your stars (cullassist/tuning.py), with a
copy of the file before it in "settings history" and a line in "Tuning log.md", both beside settings.toml.
Notes for Mother runs it on its own each time Capture One closes.
"""

import argparse
import sys
from pathlib import Path

from cullassist import _brain, report_card, settings, tuning


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv == ["kinds"]:
        print(report_card.kinds_text())
        return 0
    if len(argv) == 3 and argv[0] == "switch" and argv[2] in ("on", "off"):
        print(report_card.switch(argv[1], argv[2] == "on"))
        return 0
    own = _brain.own_dir(report_card.APP_ID)
    if len(argv) == 2 and argv[0] == "auto" and argv[1] in ("on", "off"):
        print(tuning.set_auto(own, argv[1] == "on"))
        return 0
    if argv == ["undo"]:
        print(tuning.undo(settings.USER_SETTINGS, own))
        return 0
    p = argparse.ArgumentParser(description="Grades Cull Assist's marks against your own stars. Reads only.")
    p.add_argument("--reports", help="Reports folder (default ~/Pictures/Cull Assist/Reports)")
    p.add_argument("--seen", help="Notes for Mother's seen.json (default: its own folder)")
    p.add_argument("--settings", help="settings file (default ~/Pictures/Cull Assist/settings.toml)")
    p.add_argument("--review", help="where the review goes (default ~/Pictures/Cull Assist/Report card.md)")
    args = p.parse_args(argv)
    path = Path(args.settings) if args.settings else settings.USER_SETTINGS
    loaded, _ = settings.load(path)
    values = {name: vars(section) for name, section in vars(loaded).items()}
    shown = str(path).replace(str(Path.home()), "~")
    print(report_card.run(args.reports, args.seen, values, shown, args.review, tune_path=path if path.is_file() else None))
    return 0


if __name__ == "__main__":
    sys.exit(main())
