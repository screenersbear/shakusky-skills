"""Capture One colour tags and keywords: writes the AppleScript that sets them, runs it, and
remembers which tags Cull Assist set, so a later run can update its own tags and never touch yours.
Keywords need no memory: Cull Assist only touches keywords under its own "Cull Assist" keyword."""

import json
import subprocess
from pathlib import Path

from .classify import REJECT, REVIEW

RED, YELLOW, GREEN = 1, 3, 4  # Capture One's colour tag numbers
TAG_NAMES = {0: "", RED: "red", YELLOW: "yellow", GREEN: "green"}
STATE_FILE = Path.home() / "Library" / "Application Support" / "Cull Assist" / "tag_state.json"
TEMPLATE = Path(__file__).with_name("set_color_tags.applescript")
KEYWORD_PARENT = "Cull Assist"


def tag_for(shot):
    """Red for REJECT, yellow for REVIEW, green for the only KEEP in a burst; otherwise none."""
    if shot["verdict"] == REJECT:
        return RED
    if shot["verdict"] == REVIEW:
        return YELLOW
    return GREEN if shot.get("only_keep") else 0


def quote(text):
    return '"' + str(text).replace("\\", "\\\\").replace('"', '\\"') + '"'


def as_list(names):
    return "{" + ", ".join(quote(n) for n in sorted(names)) + "}"


def keyword_text(shots):
    """One line per shot with keywords: file name, tab, keywords joined by "|". Starts and ends
    with a line break so the script can find a name exactly."""
    lines = sorted(f"{s['name']}\t{'|'.join(s['keywords'])}" for s in shots if s.get("keywords"))
    text = "\n" + "".join(line + "\n" for line in lines)
    return quote(text).replace("\n", "\\n").replace("\t", "\\t")


def load_state():
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(state):
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=0, sort_keys=True), encoding="utf-8")


def build_script(shots, collection_id, state):
    """The AppleScript text. Lists hold file names (with extension), as Capture One shows them."""
    want = {RED: [], YELLOW: [], GREEN: []}
    old = {RED: [], YELLOW: [], GREEN: []}
    for shot in shots:
        tag = tag_for(shot)
        if tag:
            want[tag].append(shot["name"])
        previous = state.get(str(shot["path"]))
        if previous in old:
            old[previous].append(shot["name"])
    values = {
        "COLLECTION_ID": quote(collection_id or ""),
        "RED_NAMES": as_list(want[RED]),
        "YELLOW_NAMES": as_list(want[YELLOW]),
        "GREEN_NAMES": as_list(want[GREEN]),
        "OLD_RED": as_list(old[RED]),
        "OLD_YELLOW": as_list(old[YELLOW]),
        "OLD_GREEN": as_list(old[GREEN]),
        "KEYWORD_PARENT": quote(KEYWORD_PARENT),
        "WANTED_KEYWORDS": keyword_text(shots),
    }
    text = TEMPLATE.read_text(encoding="utf-8")
    for key, value in values.items():
        text = text.replace("«" + key + "»", value)
    return text


def write_script(shots, collection_id, path):
    path.write_text(build_script(shots, collection_id, load_state()), encoding="utf-8")
    return path


def parse_output(text):
    """The script returns lines: SUMMARY counts, then SET name tag / LEFT name."""
    keys = ["matched", "set", "cleared", "left", "keywords_added", "keywords_removed"]
    summary = dict.fromkeys(keys, 0)
    changes, left = {}, []
    for line in text.splitlines():
        parts = line.split("\t")
        if parts[0] == "SUMMARY" and len(parts) == len(keys) + 1:
            summary = dict(zip(keys, (int(p) for p in parts[1:])))
        elif parts[0] == "SET" and len(parts) == 3:
            changes[parts[1]] = int(parts[2])
        elif parts[0] == "LEFT" and len(parts) == 2:
            left.append(parts[1])
    return summary, changes, left


def update_state(state, shots, changes, left):
    """Remember tags we set; forget shots whose tag someone else has changed since."""
    by_name = {}
    for shot in shots:
        by_name.setdefault(shot["name"], []).append(str(shot["path"]))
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


def apply(script_path, shots):
    """Run the script against Capture One. Returns the summary counts."""
    done = subprocess.run(["osascript", str(script_path)], capture_output=True, text=True, timeout=900)
    if done.returncode != 0:
        raise RuntimeError(f"Capture One didn't take the tags: {done.stderr.strip()}")
    summary, changes, left = parse_output(done.stdout)
    save_state(update_state(load_state(), shots, changes, left))
    return summary
