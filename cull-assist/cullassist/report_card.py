"""The report card: how Cull Assist's marks held up once Starky rated the session himself.

Cull Assist suggests (1 star = usable, orange = maybe, purple = misfire, blue = near-duplicate). Starky then rates
the shoot his own way (capture-one/rating-guide.md). This compares the two, frame by frame, and says:

- for Mother: plain lessons on where she was right and where he overruled her (her own folder in the inbox,
  app id cull-report-card), so she learns how good her culling is;
- for retuning: a review with the measured numbers of the frames he overruled, and which settings lines would
  have got them right. It holds no file names or session names, so it can be handed to Claude to rebuild the
  thresholds.

Where it reads from (read only; it changes nothing in Capture One, the reports or his photos):

- Cull Assist's reports, ~/Pictures/Cull Assist/Reports/*/report.csv: her mark, its reason and the numbers;
- Notes for Mother's last look at each Capture One collection (shakusky-skills/capture-one/seen.json): his stars
  and colour tags now.

A session is graded only once he has clearly rated it himself (a star or a red or yellow tag she could not have
set). Until then it is "not rated yet" and nothing is sent.
"""

import csv
import hashlib
import json
import os
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from . import _brain

APP_ID = "cull-report-card"
NAME = "Cull Assist report card"
BLURB = "After you rate a session, compares Cull Assist's marks with your stars, so Mother learns where she was right."
KINDS = [
    {"id": "agreement", "name": "Agreement",
     "says": "How often your stars agreed with Cull Assist's marks in a session, by mark and by reason, as counts."},
    {"id": "overrules", "name": "Overrules",
     "says": "Each frame where you went against her mark: its file name, her mark, its reason and your stars."},
    {"id": "lines", "name": "Settings lines",
     "says": "Which Cull Assist setting would have matched your stars better, and to what number."},
]

RED, YELLOW = 1, 3
STAR, ORANGE, PURPLE, BLUE = "1 star", "orange", "purple", "blue"
MARKS = (STAR, ORANGE, PURPLE, BLUE)

# Outcomes, frame by frame
KEPT, PROMOTED, DROPPED = "kept", "promoted", "dropped"  # her 1 star: still 1, raised to 2-5, taken back to none
USED, LEFT = "used", "left"  # her orange, purple or blue: he gave it stars anyway, or left it unrated
AGREE = {KEPT, PROMOTED, LEFT}

# Her reasons, as report.csv words them (cullassist/classify.py), grouped. Checked in this order.
REASONS = [
    ("misfire", ("Near black", "Flash misfire"), "flash misfire"),
    ("face_blown", ("Face blown out",), "face blown out"),
    ("blown", ("Blown out",), "blown out"),
    ("missed_focus", ("Missed focus",), "missed focus"),
    ("borderline_focus", ("Borderline focus",), "borderline focus"),
    ("soft_unsure", ("Eyes look soft",), "soft eyes, hard to judge"),
    ("dark_face", ("Dark face",), "dark face"),
    ("bright_face", ("Bright face",), "bright face"),
    ("soft_overall", ("No face", "Faces too small"), "soft overall, no face to judge"),
]
REASON_WORDS = {key: words for key, _, words in REASONS}
REASON_WORDS.update({"eyes_closed": "eyes closed", "burst": "near-duplicate", "usable": "usable"})

# The settings lines the review can test. direction: "below" = she flags a frame when its number is under the line.
# flags: the reasons this line is behind. pool: the marks of frames a stricter line would start to flag.
LINES = [
    {"setting": ("focus", "eye_reject_below"), "metric": "eye_sharpness", "direction": "below",
     "flags": {"missed_focus"}, "pool": {STAR, ORANGE}, "words": "missed focus (purple)"},
    {"setting": ("focus", "eye_review_below"), "metric": "eye_sharpness", "direction": "below",
     "flags": {"borderline_focus", "soft_unsure"}, "pool": {STAR}, "words": "borderline focus (orange)"},
    {"setting": ("focus", "no_face_review_below"), "metric": "centre_sharpness", "direction": "below",
     "flags": {"soft_overall"}, "pool": {STAR}, "words": "soft with no face (orange)", "only": "centre"},
    {"setting": ("exposure", "face_dark_review_mean"), "metric": "face_brightness", "direction": "below",
     "flags": {"dark_face"}, "pool": {STAR}, "words": "dark face (orange)"},
    {"setting": ("exposure", "face_blown_review_pct"), "metric": "face_white_pct", "direction": "above",
     "flags": {"bright_face"}, "pool": {STAR}, "words": "bright face (orange)"},
    {"setting": ("exposure", "face_blown_reject_pct"), "metric": "face_white_pct", "direction": "above",
     "flags": {"face_blown"}, "pool": {STAR, ORANGE}, "words": "face blown out (purple)"},
    {"setting": ("exposure", "blown_reject_pct"), "metric": "white_pct", "direction": "above",
     "flags": {"blown"}, "pool": {STAR, ORANGE}, "words": "blown out (purple)"},
    {"setting": ("misfires", "gap_stops"), "metric": "stops_darker_than_flash_shots", "direction": "above",
     "flags": {"misfire"}, "pool": {STAR, ORANGE}, "words": "flash misfire (purple)"},
    {"setting": ("eyes", "closed_below"), "metric": "eye_ratio", "direction": "below",
     "flags": {"eyes_closed"}, "pool": {STAR, ORANGE}, "words": "eyes closed (purple)"},
]
# What a wrong call costs, for weighing a new line: hiding a frame he used as a misfire or a maybe costs most,
# a frame he dropped still carrying her 1 star costs little (he unrates it in a click).
COST_HIDES_USED = 2.0
COST_FLAGS_KEPT = 2.0
COST_STAR_ON_DROPPED = 0.5
MIN_EVIDENCE = 3  # frames that must back a new line before the review suggests it
STEPS = (0.5, 0.6, 0.7, 0.8, 0.9, 1.1, 1.2, 1.3, 1.4, 1.5)  # candidate lines, as shares of the current one

HOME = Path.home()
REPORTS_DIR = HOME / "Pictures" / "Cull Assist" / "Reports"
REVIEW_FILE = HOME / "Pictures" / "Cull Assist" / "Report card.md"


# ---------- reading ----------

def number(text):
    try:
        return float(str(text).strip())
    except (TypeError, ValueError):
        return None


def reasons_of(row):
    """Her reasons for a frame's mark, as group keys (see REASONS)."""
    mark = row.get("mark", "")
    if mark == BLUE:
        return ["burst"]
    if mark == STAR:
        return ["usable"]
    found = []
    for part in (row.get("reason") or "").split(";"):
        part = part.strip()
        for key, starts, _ in REASONS:
            if part.startswith(starts) and key not in found:
                found.append(key)
                break
    if mark == PURPLE and row.get("eyes_closed") and row.get("verdict") != "REJECT":
        found.insert(0, "eyes_closed")
    return found or ["other"]


def read_report(path):
    """report.csv as a list of frames: name, her mark, her reasons, burst, and the numbers."""
    frames = []
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                if row.get("mark") not in MARKS or not row.get("file"):
                    continue
                frame = {"name": row["file"], "hers": row["mark"], "reasons": reasons_of(row),
                         "burst": row.get("burst", ""), "keeper": row.get("keep_in_burst") == "yes",
                         "judged_on": row.get("focus_judged_on", "")}
                for line in LINES:
                    frame[line["metric"]] = number(row.get(line["metric"]))
                frames.append(frame)
    except OSError:
        return []
    return frames


def report_folders(root=None):
    """Full checks (not samples), newest first. A re-run of the same session supersedes the older report."""
    root = Path(root or REPORTS_DIR)
    try:
        found = [p for p in root.iterdir() if (p / "report.csv").is_file() and not re.search(r" sample( \(\d+\))?$", p.name)]
    except OSError:
        return []
    found.sort(key=lambda p: (p / "report.csv").stat().st_mtime, reverse=True)
    kept, covered = [], set()
    for folder in found:
        names = {f["name"] for f in read_report(folder / "report.csv")}
        if names and len(names & covered) >= len(names) / 2:
            continue
        covered |= names
        kept.append(folder)
    return kept


def stem(name):
    return os.path.splitext(name)[0].lower()


def his_marks(seen, names):
    """His stars and colour tag on each of these frames, from Notes for Mother's seen.json.

    seen: { collection: { variant id: { name, rating, color } } }. Only collections that are mostly this session's
    frames count (camera file names repeat between shoots). A frame seen in more than one collection (the Capture
    folder and Selects) gets its highest stars and any red or yellow."""
    wanted = {n: n for n in names}
    wanted.update({stem(n): n for n in names})
    out = {}
    for variants in (seen or {}).values():
        if not isinstance(variants, dict):
            continue
        rows = [v for v in variants.values() if isinstance(v, dict) and v.get("name")]
        hits = [(wanted.get(v["name"]) or wanted.get(stem(v["name"])), v) for v in rows]
        hits = [(n, v) for n, v in hits if n]
        if not rows or len(hits) < len(rows) / 2:
            continue
        for name, v in hits:
            was = out.get(name, {"rating": 0, "color": 0})
            color = v.get("color") or 0
            out[name] = {"rating": max(was["rating"], int(v.get("rating") or 0)),
                         "color": color if color in (RED, YELLOW) or not was["color"] else was["color"]}
    return out


# ---------- grading ----------

def outcome(hers, his):
    """What he did with her mark."""
    if hers == STAR:
        if his["rating"] == 0:
            return DROPPED
        return KEPT if his["rating"] == 1 else PROMOTED
    return USED if his["rating"] >= 1 else LEFT


def grade(frames, his):
    """Each frame he has, with his stars, his colour and the outcome. Frames he hasn't seen are left out."""
    graded = []
    for frame in frames:
        got = his.get(frame["name"])
        if got is None:
            continue
        graded.append(dict(frame, stars=got["rating"], color=got["color"], outcome=outcome(frame["hers"], got),
                           final=got["rating"] == 5 or got["color"] in (RED, YELLOW)))
    return graded


def rated_by_him(graded):
    """Whether he has clearly rated the session: a star or a tag she never sets, or one of her marks undone."""
    return any(g["stars"] >= 2 or g["color"] in (RED, YELLOW) or g["outcome"] in (USED, DROPPED) for g in graded)


def tally(graded):
    """Counts by her mark and by her reason: { key: Counter(outcome) }, and finals among them."""
    by_mark, by_reason = defaultdict(Counter), defaultdict(Counter)
    for g in graded:
        by_mark[g["hers"]][g["outcome"]] += 1
        by_mark[g["hers"]]["final"] += g["final"]
        for reason in g["reasons"]:
            by_reason[reason][g["outcome"]] += 1
            by_reason[reason]["final"] += g["final"]
    return by_mark, by_reason


def bursts(graded):
    """How her burst picks held up: bursts he rated, ones where he used another frame than her keeper, ones where
    he used more than one frame (maybe not duplicates at all)."""
    groups = defaultdict(list)
    for g in graded:
        if g["burst"]:
            groups[g["burst"]].append(g)
    rated = other = several = 0
    for members in groups.values():
        used = [g for g in members if g["stars"] >= 1]
        if not used:
            continue
        rated += 1
        other += not any(g["keeper"] for g in used)
        several += len(used) >= 2
    return {"rated": rated, "other_frame": other, "several_used": several}


def score_line(line, graded, current, candidate):
    """(score, good, bad, details) of moving a line from current to candidate, against his stars."""
    below = line["direction"] == "below"
    loosen = candidate < current if below else candidate > current
    lo, hi = sorted((current, candidate))
    metric = line["metric"]
    good = bad = 0
    score = 0.0
    for g in graded:
        value = g.get(metric)
        if value is None or (line.get("only") and g["judged_on"] != line["only"]):
            continue
        if not lo <= value < hi:  # she flags below a line (value < line) or at and above it (value >= line)
            continue
        if loosen:  # frames only this line flags would no longer be flagged
            if set(g["reasons"]) <= line["flags"] and g["hers"] in (ORANGE, PURPLE):
                if g["outcome"] == USED:
                    good += 1
                    score += COST_HIDES_USED
                else:
                    bad += 1
                    score -= COST_STAR_ON_DROPPED
        elif g["hers"] in line["pool"] and not set(g["reasons"]) & line["flags"]:
            if g["outcome"] in (DROPPED, LEFT):
                good += 1
                score += COST_STAR_ON_DROPPED
            else:
                bad += 1
                score -= COST_FLAGS_KEPT * (1.5 if g["final"] else 1)
    return score, good, bad


def suggest(graded, settings):
    """Per settings line: its current number, what his stars say about the frames it flagged, and a better number
    when enough frames back one. settings: {section: {key: value}}."""
    out = []
    for line in LINES:
        section, key = line["setting"]
        current = (settings.get(section) or {}).get(key)
        if not isinstance(current, (int, float)):
            continue
        flagged = [g for g in graded if set(g["reasons"]) & line["flags"]]
        used = sorted(g[line["metric"]] for g in flagged if g["outcome"] == USED and g.get(line["metric"]) is not None)
        left = sorted(g[line["metric"]] for g in flagged if g["outcome"] == LEFT and g.get(line["metric"]) is not None)
        best = None
        for step in sorted(STEPS, key=lambda f: abs(f - 1)):  # on a tie, the smaller change wins
            candidate = round(current * step, 2 if current < 10 else 0)
            score, good, bad = score_line(line, graded, current, candidate)
            if good >= MIN_EVIDENCE and score > 0 and (best is None or score > best["score"]):
                best = {"to": candidate, "score": score, "good": good, "bad": bad}
        out.append({"setting": "%s.%s" % (section, key), "words": line["words"], "now": current,
                    "flagged": len(flagged), "used": used, "left": left, "best": best,
                    "loosen": best is not None and ((best["to"] < current) == (line["direction"] == "below"))})
    return out


# ---------- words ----------

def pct(part, whole):
    return "%d%%" % round(100 * part / whole) if whole else "-"


def mark_line(mark, counts):
    total = sum(v for k, v in counts.items() if k != "final")
    if mark == STAR:
        agree = counts[KEPT] + counts[PROMOTED]
        return ("Her %d 1-stars: you kept %d (%s), raised %d, took %d back to none; %d became finals."
                % (total, agree, pct(agree, total), counts[PROMOTED], counts[DROPPED], counts["final"]))
    words = {ORANGE: "maybes (orange)", PURPLE: "misfires (purple)", BLUE: "near-duplicates (blue)"}[mark]
    return ("Her %d %s: you left %d (%s), used %d; %d became finals."
            % (total, words, counts[LEFT], pct(counts[LEFT], total), counts[USED], counts["final"]))


def session_lessons(label, graded, at, key):
    """Plain lessons for Mother, one per mark, plus the overall agreement."""
    by_mark, by_reason = tally(graded)
    agree = sum(1 for g in graded if g["outcome"] in AGREE)
    notes = [_brain.lesson("report-card:%s" % key, "Cull Assist on %s: your stars agreed with %d of %d of her marks (%s)."
                           % (label, agree, len(graded), pct(agree, len(graded))), "agreement", at, label)]
    for mark in MARKS:
        if by_mark.get(mark):
            notes.append(_brain.lesson("report-card:%s:%s" % (key, mark.replace(" ", "")),
                                       "Cull Assist on %s. %s" % (label, mark_line(mark, by_mark[mark])), "agreement", at, label))
    return notes


def overall_lessons(graded, at):
    """Running lessons over every rated session: per reason, how often he used what she flagged."""
    _, by_reason = tally(graded)
    notes = []
    for reason, counts in sorted(by_reason.items()):
        if reason in ("usable", "other"):
            continue
        total = counts[USED] + counts[LEFT]
        if total < MIN_EVIDENCE:
            continue
        notes.append(_brain.lesson(
            "report-card:reason:%s" % reason,
            "When Cull Assist marks a frame for %s, you still use it %d of %d times (%s)%s."
            % (REASON_WORDS.get(reason, reason), counts[USED], total, pct(counts[USED], total),
               ", %d as finals" % counts["final"] if counts["final"] else ""),
            "agreement", at, REASON_WORDS.get(reason, reason)))
    return notes


def line_lessons(suggestions, at):
    notes = []
    for s in suggestions:
        if not s["best"]:
            continue
        notes.append(_brain.lesson(
            "report-card:line:%s" % s["setting"],
            "Your stars suggest moving Cull Assist's %s line (%s) from %g to %g: %d frames would match you better, %d worse."
            % (s["words"], s["setting"], s["now"], s["best"]["to"], s["best"]["good"], s["best"]["bad"]),
            "lines", at, s["setting"]))
    return notes


def overrule_actions(graded, at, already):
    """One line per frame where he went against her mark, sent once per outcome."""
    lines = []
    for g in graded:
        if g["outcome"] in AGREE or already.get(g["name"]) == g["outcome"]:
            continue
        context = {"hers": g["hers"], "why": REASON_WORDS.get(g["reasons"][0], g["reasons"][0]),
                   "stars": g["stars"], "final": g["final"]}
        lines.append(_brain.action(APP_ID, "overrules", "change", g["name"], at, context))
    return lines


# ---------- the review (for retuning; no file or session names) ----------

def spread(values):
    if not values:
        return "-"
    if len(values) <= 8:
        return ", ".join("%g" % round(v, 1) for v in values)
    q = lambda f: values[min(len(values) - 1, int(f * (len(values) - 1)))]  # noqa: E731
    return "%g / %g / %g / %g / %g (min, quarter, middle, three quarters, max)" % tuple(
        round(q(f), 1) for f in (0, 0.25, 0.5, 0.75, 1))


def review_text(sessions, graded, suggestions, settings_path, at, changes=()):
    """The review as Markdown. sessions: [{date, shots, graded, agree}]."""
    by_mark, by_reason = tally(graded)
    out = ["# Cull Assist report card", "",
           "Made %s from %d rated session%s (%d frames he has rated). Cull Assist's marks against Starky's own stars."
           % (at[:10], len(sessions), "" if len(sessions) == 1 else "s", len(graded)),
           "No file or session names are in this file, so it can be handed to Claude to retune the settings.", "",
           "## Sessions", "", "| Checked | Frames in report | Frames he rated | Agreed |", "| --- | --- | --- | --- |"]
    for s in sessions:
        out.append("| %s | %d | %d | %s |" % (s["date"], s["shots"], s["graded"], pct(s["agree"], s["graded"])))
    if changes:
        out += ["", "## Tuned itself this time", ""]
        out += ["- `%s.%s` %g → %g (%s): %d frames now match his stars better, %d worse."
                % (c["section"], c["key"], c["now"], c["to"], c["words"], c["good"], c["bad"]) for c in changes]
        out += ["", "The suggestions below were worked out with the numbers before this change."]
    out += ["", "## By her mark", ""]
    for mark in MARKS:
        if by_mark.get(mark):
            out.append("- " + mark_line(mark, by_mark[mark]))
    out += ["", "## By her reason", "", "| Reason | Flagged | He used | He left | Finals |", "| --- | --- | --- | --- | --- |"]
    for reason, counts in sorted(by_reason.items(), key=lambda kv: -sum(kv[1].values())):
        if reason in ("usable",):
            continue
        out.append("| %s | %d | %d | %d | %d |" % (REASON_WORDS.get(reason, reason), counts[USED] + counts[LEFT],
                                                   counts[USED], counts[LEFT], counts["final"]))
    b = bursts(graded)
    out += ["", "## Bursts", "",
            "%d burst%s he rated: in %d he used a different frame than her keeper, in %d he used two or more frames "
            "(if that is often, the frames were not really duplicates: lower `bursts.max_hash_distance`)."
            % (b["rated"], "" if b["rated"] == 1 else "s", b["other_frame"], b["several_used"]), "",
            "## Settings lines", "",
            "Settings file: `%s`. A suggestion needs at least %d frames behind it and weighs a frame he used but she "
            "flagged %g times as much as a frame he dropped that still had her star. First guesses: check them on a "
            "Sample before keeping them." % (settings_path, MIN_EVIDENCE, COST_HIDES_USED / COST_STAR_ON_DROPPED), ""]
    quiet = [s["setting"] for s in suggestions if not s["flagged"] and not s["best"]]
    for s in suggestions:
        if s["setting"] in quiet:
            continue
        out.append("### `%s` = %g (%s)" % (s["setting"], s["now"], s["words"]))
        out.append("")
        out.append("- Flagged %d; he used %d, left %d." % (s["flagged"], len(s["used"]), len(s["left"])))
        out.append("- Numbers of the ones he used: %s" % spread(s["used"]))
        out.append("- Numbers of the ones he left: %s" % spread(s["left"]))
        if s["best"]:
            out.append("- **Suggest %g** (%s): %d frames would match his stars better, %d worse."
                       % (s["best"]["to"], "looser" if s["loosen"] else "stricter", s["best"]["good"], s["best"]["bad"]))
        else:
            out.append("- Keep it: not enough frames say otherwise.")
        out.append("")
    if quiet:
        out.append("No frames flagged yet for: %s." % ", ".join("`%s`" % q for q in quiet))
    return "\n".join(out)


def frames_csv(graded, path):
    """report-card.csv beside the report: one row per frame he rated (stays on the Mac: it has file names)."""
    columns = ["file", "her_mark", "her_reasons", "his_stars", "his_colour", "outcome", "final"]
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        for g in graded:
            writer.writerow({"file": g["name"], "her_mark": g["hers"],
                             "her_reasons": "; ".join(REASON_WORDS.get(r, r) for r in g["reasons"]),
                             "his_stars": g["stars"], "his_colour": g["color"] or "", "outcome": g["outcome"],
                             "final": "yes" if g["final"] else ""})


# ---------- one run ----------

def folder_date(folder):
    found = re.search(r"(\d{4}-\d{2}-\d{2}) \d{4}", folder.name)
    if found:
        return found.group(1)
    return datetime.fromtimestamp((folder / "report.csv").stat().st_mtime).strftime("%Y-%m-%d")


def folder_key(folder):
    """A short id for a report folder that carries no name: its date and a hash."""
    return "%s-%s" % (folder_date(folder), hashlib.sha1(folder.name.encode("utf-8")).hexdigest()[:6])


def run(reports=None, seen_path=None, settings=None, settings_path="settings.toml", review_path=None,
        env=None, clock=None, tune_path=None):
    """Grade every rated session, write the review and each report-card.csv, tune the settings file at tune_path
    when a newly rated session clearly calls for it (tuning.py), and hand Mother what changed. Gives a short summary
    in words."""
    env = os.environ if env is None else env
    at = _brain.now_iso(clock)
    own = _brain.own_dir(APP_ID, env)
    seen = _brain.load_json(seen_path or os.path.join(_brain.own_dir("capture-one", env), "seen.json"), {})
    sent = _brain.load_json(os.path.join(own, "sent.json"), {})
    switches = _brain.load_json(os.path.join(own, "switches.json"), {})
    sessions, everything, notes, actions, waiting, keys = [], [], [], [], 0, []
    for folder in report_folders(reports):
        frames = read_report(folder / "report.csv")
        graded = grade(frames, his_marks(seen, [f["name"] for f in frames]))
        if not graded or not rated_by_him(graded):
            waiting += 1
            continue
        key = folder_key(folder)
        keys.append(key)
        try:
            frames_csv(graded, folder / "report-card.csv")
        except OSError:
            pass
        agree = sum(1 for g in graded if g["outcome"] in AGREE)
        sessions.append({"date": folder_date(folder), "shots": len(frames), "graded": len(graded), "agree": agree})
        everything += graded
        before = sent.get(key, {})
        digest = hashlib.sha1(json.dumps(sorted((g["name"], g["outcome"]) for g in graded)).encode()).hexdigest()
        if before.get("digest") != digest:
            notes += session_lessons("the shoot checked " + folder_date(folder), graded, at, key)
            actions += overrule_actions(graded, at, before.get("outcomes", {}))
            sent[key] = {"digest": digest, "outcomes": {g["name"]: g["outcome"] for g in graded if g["outcome"] not in AGREE}}
    if not sessions:
        return "No session rated yet (%d report%s waiting for your stars)." % (waiting, "" if waiting == 1 else "s")
    suggestions = suggest(everything, settings or {})
    changes = []
    if tune_path:
        from . import tuning
        changes = tuning.tune(everything, settings or {}, keys, tune_path, own)
        notes += tuning.lessons(changes, at)
    review = review_text(sessions, everything, suggestions, settings_path, at, changes)
    try:
        path = Path(review_path or REVIEW_FILE)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(review, encoding="utf-8")
    except OSError:
        pass
    if notes or actions:  # running lessons go with new grades or a change, so an unchanged run sends nothing
        notes += overall_lessons(everything, at) + line_lessons(suggestions, at)
        app = _brain.app_json(APP_ID, NAME, BLURB, KINDS, switches)
        if _brain.hand_over(app, notes, actions, _brain.connected_dir(env), clock):
            _brain.save_json(os.path.join(own, "sent.json"), sent)
    agree = sum(s["agree"] for s in sessions)
    graded_count = sum(s["graded"] for s in sessions)
    ideas = sum(1 for s in suggestions if s["best"])
    return ("%d session%s rated: your stars agreed with %s of Cull Assist's marks. %d suggestion%s.%s Review: %s"
            % (len(sessions), "" if len(sessions) == 1 else "s", pct(agree, graded_count), ideas,
               "" if ideas == 1 else "s", tuning.words(changes) if changes else "", review_path or REVIEW_FILE))


def kinds_text(env=None):
    switches = _brain.load_json(os.path.join(_brain.own_dir(APP_ID, env), "switches.json"), {})
    return "\n".join("%s  %s: %s" % ("on " if switches.get(k["id"], True) else "off", k["name"], k["says"]) for k in KINDS)


def switch(kind, on, env=None):
    if kind not in [k["id"] for k in KINDS]:
        return "No kind called %s. Kinds: %s." % (kind, ", ".join(k["id"] for k in KINDS))
    path = os.path.join(_brain.own_dir(APP_ID, env), "switches.json")
    switches = _brain.load_json(path, {})
    switches[kind] = on
    _brain.save_json(path, switches)
    return "%s is %s." % (kind, "on" if on else "off")

