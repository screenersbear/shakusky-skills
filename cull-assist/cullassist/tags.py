"""Capture One marks, by Starky's rating guide (capture-one/rating-guide.md): writes the AppleScript
that sets them, runs it, and remembers which marks Cull Assist set, so a later run updates only its own.

- 1 star on every shot it thinks is usable, the same as his own first cull, and only on a shot with no
  stars yet. It never changes or removes a star, and never sets 2 to 5.
- Colour tags he doesn't use on the rest: orange = maybe, purple = misfire (missed focus, flash
  misfire, blown out, closed eyes), blue = a near-duplicate in a burst (the one to keep gets the star).
- Never red or yellow: those are his 5s (red = a collaborator's pick, yellow = his own). A red or
  yellow tag is never set, changed or cleared, even one an older Cull Assist set.
- No keywords. Keywords an older Cull Assist added under "Cull Assist" are taken off; his own never.
"""

import json
import subprocess
from pathlib import Path

from .classify import REJECT, REVIEW, SKIPPED

RED, ORANGE, YELLOW, GREEN, BLUE, PURPLE = 1, 2, 3, 4, 5, 7  # Capture One's colour tag numbers
HIS = (RED, YELLOW)  # his 5s: never written
OURS = (ORANGE, GREEN, BLUE, PURPLE)  # colours a Cull Assist run may have set and may update (green: older runs)
ONE_STAR = "1 star"
TAG_NAMES = {0: "", ORANGE: "orange", BLUE: "blue", PURPLE: "purple"}
STATE_FILE = Path.home() / "Library" / "Application Support" / "Cull Assist" / "tag_state.json"
STARS_FILE = Path.home() / "Library" / "Application Support" / "Cull Assist" / "star_state.json"
TEMPLATE = Path(__file__).with_name("set_color_tags.applescript")
KEYWORD_PARENT = "Cull Assist"


def tag_for(shot):
    """The colour tag a shot should have: purple, blue, orange, or none (usable: it gets 1 star)."""
    if shot["verdict"] == SKIPPED:
        return 0
    if shot["verdict"] == REJECT or (shot.get("scores") or {}).get("eyes_closed"):
        return PURPLE
    if shot.get("burst") and not shot.get("keep"):
        return BLUE
    return ORANGE if shot["verdict"] == REVIEW else 0


def star_for(shot):
    """1 when the shot is usable: measured, no colour tag."""
    return 1 if shot["verdict"] != SKIPPED and not tag_for(shot) else 0


def mark_for(shot):
    """The mark in words, for the report: "1 star", "orange", "purple", "blue" or ""."""
    return ONE_STAR if star_for(shot) else TAG_NAMES[tag_for(shot)]


def why_for(shot, keepers):
    """Why the mark, in words. keepers: burst -> the name of the shot she would keep."""
    tag = tag_for(shot)
    if tag == PURPLE:
        return "; ".join(shot["reasons"]) or "Eyes closed"
    if tag == BLUE:
        keep = keepers.get(shot["burst"])
        return f"Near-duplicate in {shot['burst']}; " + (f"she would keep {keep}" if keep else "no usable shot in it")
    if tag == ORANGE:
        return "Maybe: " + "; ".join(shot["reasons"])
    return "Usable" if star_for(shot) else ""


def keepers_of(shots):
    """burst -> the name of the shot she would keep in it."""
    return {s["burst"]: s["name"] for s in shots if s.get("burst") and s.get("keep")}


def quote(text):
    return '"' + str(text).replace("\\", "\\\\").replace('"', '\\"') + '"'


def as_list(names):
    return "{" + ", ".join(quote(n) for n in sorted(names)) + "}"


def load_state(path=None):
    try:
        return json.loads((path or STATE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(state, path=None):
    path = path or STATE_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=0, sort_keys=True), encoding="utf-8")


def build_script(shots, collection_id, state):
    """The AppleScript text. Lists hold file names (with extension), as Capture One shows them. Only
    colours of ours from earlier runs are handed over as earlier tags: a red or yellow never is."""
    want = {ORANGE: [], BLUE: [], PURPLE: []}
    old = {tag: [] for tag in OURS}
    stars = []
    for shot in shots:
        tag = tag_for(shot)
        if tag:
            want[tag].append(shot["name"])
        elif star_for(shot):
            stars.append(shot["name"])
        previous = state.get(str(shot["path"]))
        if previous in old:
            old[previous].append(shot["name"])
    values = {
        "COLLECTION_ID": quote(collection_id or ""),
        "STAR_NAMES": as_list(stars),
        "ORANGE_NAMES": as_list(want[ORANGE]),
        "BLUE_NAMES": as_list(want[BLUE]),
        "PURPLE_NAMES": as_list(want[PURPLE]),
        "OLD_ORANGE": as_list(old[ORANGE]),
        "OLD_GREEN": as_list(old[GREEN]),
        "OLD_BLUE": as_list(old[BLUE]),
        "OLD_PURPLE": as_list(old[PURPLE]),
        "KEYWORD_PARENT": quote(KEYWORD_PARENT),
    }
    text = TEMPLATE.read_text(encoding="utf-8")
    for key, value in values.items():
        text = text.replace("«" + key + "»", value)
    return text


def write_script(shots, collection_id, path):
    path.write_text(build_script(shots, collection_id, load_state()), encoding="utf-8")
    return path


def parse_output(text):
    """The script returns lines: SUMMARY counts, then SET name tag / LEFT name / STAR name."""
    keys = ["matched", "set", "cleared", "left", "stars", "keywords_removed"]
    summary = dict.fromkeys(keys, 0)
    changes, left, stars = {}, [], []
    for line in text.splitlines():
        parts = line.split("\t")
        if parts[0] == "SUMMARY" and len(parts) == len(keys) + 1:
            summary = dict(zip(keys, (int(p) for p in parts[1:])))
        elif parts[0] == "SET" and len(parts) == 3:
            changes[parts[1]] = int(parts[2])
        elif parts[0] == "LEFT" and len(parts) == 2:
            left.append(parts[1])
        elif parts[0] == "STAR" and len(parts) == 2:
            stars.append(parts[1])
    return summary, changes, left, stars


def update_state(state, shots, changes, left):
    """Remember the colours we set; forget shots whose tag someone else has changed since, and any
    red or yellow an older Cull Assist set (those are his now)."""
    by_name = {}
    for shot in shots:
        by_name.setdefault(shot["name"], []).append(str(shot["path"]))
        if state.get(str(shot["path"])) in HIS:
            state.pop(str(shot["path"]))
    for name, tag in changes.items():
        for path in by_name.get(name, []):
            if tag:
                state[path] = tag
            else:
                state.pop(path, None)
    for name in left:
        for path in by_name.get(name, []):
            state.pop(path, None)
    for shot in shots:  # tags already right from an earlier run stay ours
        tag = tag_for(shot)
        if tag and shot["name"] not in changes and shot["name"] not in left and str(shot["path"]) in state:
            state[str(shot["path"])] = tag
    return state


def remember_stars(starred, shots, path=None):
    """The shots she gave 1 star, kept so Mother can tell her stars from his: { path: true }."""
    kept = load_state(path or STARS_FILE)
    names = set(starred)
    kept.update({str(s["path"]): True for s in shots if s["name"] in names})
    save_state(kept, path or STARS_FILE)
    return kept


def apply(script_path, shots):
    """Run the script against Capture One. Returns the summary counts."""
    done = subprocess.run(["osascript", str(script_path)], capture_output=True, text=True, timeout=900)
    if done.returncode != 0:
        raise RuntimeError(f"Capture One didn't take the marks: {done.stderr.strip()}")
    summary, changes, left, stars = parse_output(done.stdout)
    save_state(update_state(load_state(), shots, changes, left))
    remember_stars(stars, shots)
    return summary
