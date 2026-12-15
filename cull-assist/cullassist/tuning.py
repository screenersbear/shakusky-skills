"""Cull Assist tunes itself: after a newly rated session, the report card may move a settings line a small step
toward Starky's own stars. Nothing leaves the Mac.

- Only the lines the report card tests (report_card.LINES), never [faces] or anything else.
- At most 20% per step, and only when at least AUTO_MIN_GOOD frames back the change and they outnumber the frames it
  would get wrong AUTO_RATIO to 1.
- Only once per newly rated session, so re-running on the same sessions never keeps nudging a line.
- Every change keeps a copy of the settings file before it (settings history/), adds a line to Tuning log.md, and
  can be undone: report_card.py undo. report_card.py auto off stops it.
"""

import os
import re
import shutil
from datetime import datetime
from pathlib import Path

from . import report_card as rc

AUTO_MIN_GOOD = 5
AUTO_RATIO = 3
AUTO_STEPS = (0.9, 1.1, 0.8, 1.2)  # the smaller step first; a tie keeps it


def state_path(own):
    return os.path.join(own, "tuning.json")


def load_state(own):
    got = rc._brain.load_json(state_path(own), {})
    return got if isinstance(got, dict) else {}


def set_auto(own, on):
    state = load_state(own)
    state["on"] = bool(on)
    rc._brain.save_json(state_path(own), state)
    return "Self-tuning is %s." % ("on" if on else "off: the report card only suggests")


def same_kind(current, value):
    """The new number in the same kind as the old (the settings file refuses 120.0 where it expects 120)."""
    if isinstance(current, int) and not isinstance(current, bool):
        return int(round(value))
    return round(float(value), 2)


def choose(graded, settings):
    """The changes his stars clearly back: [{section, key, now, to, good, bad, words}]."""
    out = []
    for line in rc.LINES:
        section, key = line["setting"]
        current = (settings.get(section) or {}).get(key)
        if not isinstance(current, (int, float)) or isinstance(current, bool) or not current:
            continue
        best = None
        for step in AUTO_STEPS:
            to = same_kind(current, current * step)
            if to == current:
                continue
            score, good, bad = rc.score_line(line, graded, current, to)
            if good >= AUTO_MIN_GOOD and good >= AUTO_RATIO * bad and score > 0 and (best is None or score > best["score"]):
                best = {"section": section, "key": key, "now": current, "to": to, "good": good, "bad": bad,
                        "score": score, "words": line["words"]}
        if best:
            out.append(best)
    return out


def text_of(value):
    return "%g" % value if isinstance(value, float) else str(value)


def set_value(text, section, key, value):
    """The settings file's text with one number changed, comments and layout kept. A line he deleted (so it used
    the default) is added back under its section."""
    lines = text.splitlines(keepends=True)
    start = None
    for i, line in enumerate(lines):
        if re.match(r"\s*\[%s\]\s*(#.*)?$" % re.escape(section), line):
            start = i
            break
    if start is None:
        sep = "" if not text or text.endswith("\n") else "\n"
        return "%s%s\n[%s]\n%s = %s\n" % (text, sep, section, key, text_of(value))
    end = len(lines)
    for i in range(start + 1, len(lines)):
        if re.match(r"\s*\[", lines[i]):
            end = i
            break
    pattern = re.compile(r"^(\s*%s\s*=\s*)([^#\s]+)(.*)$" % re.escape(key), re.S)
    for i in range(start + 1, end):
        found = pattern.match(lines[i])
        if found:
            lines[i] = found.group(1) + text_of(value) + found.group(3)
            return "".join(lines)
    lines.insert(start + 1, "%s = %s\n" % (key, text_of(value)))
    return "".join(lines)


def history_dir(settings_path):
    return Path(settings_path).parent / "settings history"


def log_path(settings_path):
    return Path(settings_path).parent / "Tuning log.md"


def apply(changes, settings_path, now=None):
    """Write the changes, keeping a copy of the file before them. Gives True when written."""
    path = Path(settings_path)
    now = now or datetime.now()
    try:
        text = path.read_text(encoding="utf-8")
        keep = history_dir(path)
        keep.mkdir(parents=True, exist_ok=True)
        backup = keep / ("settings %s.toml" % now.strftime("%Y-%m-%d %H%M%S"))
        shutil.copyfile(path, backup)
        for c in changes:
            text = set_value(text, c["section"], c["key"], c["to"])
        path.write_text(text, encoding="utf-8")
        with open(log_path(path), "a", encoding="utf-8") as log:
            if log.tell() == 0:
                log.write("# Cull Assist tuning log\n\nEach change the report card made on its own. Undo the last one: "
                          "`report_card.py undo`. Stop it: `report_card.py auto off`.\n\n")
            for c in changes:
                log.write("- %s: `%s.%s` %s → %s (%s). %d frames now match your stars better, %d worse.\n"
                          % (now.strftime("%Y-%m-%d %H:%M"), c["section"], c["key"], text_of(c["now"]), text_of(c["to"]),
                             c["words"], c["good"], c["bad"]))
        return True
    except OSError:
        return False


def tune(graded, settings, session_keys, settings_path, own, now=None):
    """After a newly rated session, apply the changes his stars clearly back. Gives the changes made."""
    state = load_state(own)
    if state.get("on") is False or not settings_path or not Path(settings_path).is_file():
        return []
    keys = sorted(session_keys)
    if keys == state.get("sessions"):
        return []
    changes = choose(graded, settings)
    if changes and not apply(changes, settings_path, now):
        return []
    state["sessions"] = keys
    rc._brain.save_json(state_path(own), state)
    return changes


def undo(settings_path, own):
    """Put back the settings file as it was before the last change."""
    keep = history_dir(settings_path)
    try:
        backups = sorted(keep.glob("settings *.toml"))
    except OSError:
        backups = []
    if not backups:
        return "Nothing to undo."
    last = backups[-1]
    shutil.copyfile(last, settings_path)
    undone = keep / ("undone " + last.name)
    os.replace(last, undone)
    with open(log_path(settings_path), "a", encoding="utf-8") as log:
        log.write("- %s: undone, the settings are back to %s.\n" % (datetime.now().strftime("%Y-%m-%d %H:%M"), last.name))
    return "Settings put back to %s." % last.name


def lessons(changes, at):
    return [rc._brain.lesson(
        "report-card:tuned:%s.%s" % (c["section"], c["key"]),
        "Cull Assist tuned itself to your stars: %s line (%s.%s) moved from %s to %s; %d frames match you better, %d worse."
        % (c["words"], c["section"], c["key"], text_of(c["now"]), text_of(c["to"]), c["good"], c["bad"]),
        "lines", at, "%s.%s" % (c["section"], c["key"])) for c in changes]


def words(changes):
    if not changes:
        return ""
    return " Tuned itself: %s." % "; ".join("%s.%s %s → %s" % (c["section"], c["key"], text_of(c["now"]), text_of(c["to"]))
                                            for c in changes)

