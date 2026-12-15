import csv
import json
import os
from datetime import datetime, timezone

from cullassist import report_card as rc
from cullassist.report_csv import COLUMNS

AT = datetime(2026, 12, 15, 18, 0, tzinfo=timezone.utc)
SETTINGS = {"focus": {"eye_reject_below": 150, "eye_review_below": 350, "no_face_review_below": 25},
            "exposure": {"face_dark_review_mean": 40, "face_blown_review_pct": 15, "face_blown_reject_pct": 50,
                         "blown_reject_pct": 75},
            "misfires": {"gap_stops": 2.5}, "eyes": {"closed_below": 0.15}}


def row(name, mark, reason="", verdict=None, eye=800, **more):
    verdict = verdict or {"1 star": "KEEP", "orange": "REVIEW", "purple": "REJECT", "blue": "KEEP"}[mark]
    out = dict.fromkeys(COLUMNS, "")
    out.update({"file": name, "mark": mark, "reason": reason, "verdict": verdict, "eye_sharpness": eye,
                "focus_judged_on": "eyes", "eye_ratio": 0.3, "face_brightness": 120})
    out.update(more)
    return out


def write_report(folder, rows):
    folder.mkdir(parents=True)
    with open(folder / "report.csv", "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def session(tmp_path):
    """A shoot: 6 of her stars, 5 missed-focus purples he partly used, 1 orange, a burst, closed eyes."""
    rows = [row(f"A_{i:03}.CR3", "1 star") for i in range(6)]
    rows += [row(f"A_1{i:02}.CR3", "purple", f"Missed focus on the face (eye sharpness {120 + i})", eye=120 + i) for i in range(5)]
    rows += [row("A_200.CR3", "orange", "Borderline focus on the face (eye sharpness 300)", eye=300)]
    rows += [row("A_300.CR3", "1 star", burst="Burst 01", keep_in_burst="yes"),
             row("A_301.CR3", "blue", burst="Burst 01")]
    rows += [row("A_400.CR3", "purple", "", verdict="KEEP", eyes_closed="main face", eye_ratio=0.1)]
    rows += [row("A_500.CR3", "", verdict="SKIPPED")]
    write_report(tmp_path / "Reports" / "Shoot Capture 2026-12-10 1900", rows)
    his = {"A_000.CR3": (1, 0), "A_001.CR3": (5, 3), "A_002.CR3": (0, 0), "A_003.CR3": (1, 0), "A_004.CR3": (1, 0),
           "A_005.CR3": (1, 0), "A_100.CR3": (0, 0), "A_101.CR3": (1, 0), "A_102.CR3": (5, 1), "A_103.CR3": (1, 0),
           "A_104.CR3": (1, 0), "A_200.CR3": (1, 0), "A_300.CR3": (0, 0), "A_301.CR3": (4, 0), "A_400.CR3": (0, 0)}
    seen = {"Capture": {f"v{i}": {"name": n, "rating": r, "color": c, "pick": False}
                        for i, (n, (r, c)) in enumerate(his.items())},
            "Other shoot": {"x1": {"name": "A_001.CR3", "rating": 0, "color": 0}, "x2": {"name": "B_1.CR3", "rating": 0},
                            "x3": {"name": "B_2.CR3", "rating": 3}}}
    seen_path = tmp_path / "seen.json"
    seen_path.write_text(json.dumps(seen))
    return seen_path


def env(tmp_path):
    return {"BRAIN_CONNECTED_DIR": str(tmp_path / "connected"), "SHAKUSKY_SKILLS_DIR": str(tmp_path / "skills")}


def run(tmp_path, when=AT):
    return rc.run(tmp_path / "Reports", tmp_path / "seen.json", SETTINGS, "~/Pictures/Cull Assist/settings.toml",
                  tmp_path / "Report card.md", env(tmp_path), lambda: when)


def inbox_files(tmp_path):
    folder = tmp_path / "connected" / "inbox"
    return sorted(folder.iterdir()) if folder.exists() else []


def test_reasons_are_grouped():
    assert rc.reasons_of({"mark": "purple", "reason": "Missed focus on the face (eye sharpness 90); Dark face (average brightness 30)"}) == ["missed_focus", "dark_face"]
    assert rc.reasons_of({"mark": "purple", "reason": "Face blown out (60% clipped white)", "verdict": "REJECT"}) == ["face_blown"]
    assert rc.reasons_of({"mark": "purple", "reason": "", "verdict": "KEEP", "eyes_closed": "main face"}) == ["eyes_closed"]
    assert rc.reasons_of({"mark": "blue"}) == ["burst"] and rc.reasons_of({"mark": "1 star"}) == ["usable"]


def test_his_marks_come_only_from_this_shoots_collections(tmp_path):
    seen = json.loads(session(tmp_path).read_text())
    names = [f["name"] for f in rc.read_report(tmp_path / "Reports" / "Shoot Capture 2026-12-10 1900" / "report.csv")]
    his = rc.his_marks(seen, names)
    assert his["A_001.CR3"] == {"rating": 5, "color": 3}  # "Other shoot" is mostly other frames: ignored
    assert "A_500.CR3" not in names and len(his) == 15


def test_his_marks_merge_collections_and_match_without_extension():
    seen = {"Capture": {"1": {"name": "A_1.CR3", "rating": 1, "color": 0}},
            "Selects": {"2": {"name": "A_1", "rating": 5, "color": 1}}}
    assert rc.his_marks(seen, ["A_1.CR3"]) == {"A_1.CR3": {"rating": 5, "color": 1}}


def test_outcomes():
    assert rc.outcome("1 star", {"rating": 0}) == rc.DROPPED
    assert rc.outcome("1 star", {"rating": 1}) == rc.KEPT
    assert rc.outcome("1 star", {"rating": 3}) == rc.PROMOTED
    assert rc.outcome("purple", {"rating": 2}) == rc.USED
    assert rc.outcome("orange", {"rating": 0}) == rc.LEFT


def test_not_rated_yet_sends_nothing(tmp_path):
    write_report(tmp_path / "Reports" / "Shoot 2026-12-10 1900", [row("A_1.CR3", "1 star"), row("A_2.CR3", "purple", "Missed focus")])
    (tmp_path / "seen.json").write_text(json.dumps({"C": {"1": {"name": "A_1.CR3", "rating": 1, "color": 0},
                                                          "2": {"name": "A_2.CR3", "rating": 0, "color": 0}}}))
    assert run(tmp_path).startswith("No session rated yet (1 report")
    assert inbox_files(tmp_path) == [] and not (tmp_path / "Report card.md").exists()


def test_samples_and_superseded_reports_are_skipped(tmp_path):
    session(tmp_path)
    write_report(tmp_path / "Reports" / "Shoot Capture 2026-12-09 1900 sample", [row("A_000.CR3", "purple", "Missed focus")])
    older = tmp_path / "Reports" / "Shoot Capture 2026-12-08 1900"
    write_report(older, [row("A_000.CR3", "purple", "Missed focus"), row("A_001.CR3", "1 star")])
    os.utime(older / "report.csv", (1, 1))
    assert [f.name for f in rc.report_folders(tmp_path / "Reports")] == ["Shoot Capture 2026-12-10 1900"]


def test_a_rated_session_is_graded_for_mother_and_for_retuning(tmp_path):
    session(tmp_path)
    said = run(tmp_path)
    assert said.startswith("1 session rated: your stars agreed with")

    [handed] = inbox_files(tmp_path)
    got = json.loads(handed.read_text())
    assert got["app"]["id"] == "cull-report-card" and [k["id"] for k in got["app"]["kinds"]] == ["agreement", "overrules", "lines"]
    texts = {n["id"]: n["text"] for n in got["notes"]}
    key = [k for k in texts if k.count(":") == 1 and k.startswith("report-card:2026-12-10")][0]
    assert "agreed with 7 of 15 of her marks (47%)" in texts[key]
    assert "Her 7 1-stars: you kept 5 (71%), raised 1, took 2 back to none; 1 became finals." in texts[key + ":1star"]
    assert "Her 6 misfires (purple): you left 2 (33%), used 4; 1 became finals." in texts[key + ":purple"]
    assert texts["report-card:reason:missed_focus"].startswith("When Cull Assist marks a frame for missed focus, you still use it 4 of 5 times (80%), 1 as finals")
    assert "report-card:line:focus.eye_reject_below" in texts
    for note in got["notes"]:
        assert set(note) <= {"v", "at", "kind", "id", "text", "topic", "about"} and len(note["text"]) <= 240
    overruled = {a["item"]: a["context"] for a in got["actions"]}
    assert overruled["A_102.CR3"] == {"hers": "purple", "why": "missed focus", "stars": 5, "final": True}
    assert set(overruled) == {"A_002.CR3", "A_101.CR3", "A_102.CR3", "A_103.CR3", "A_104.CR3", "A_200.CR3", "A_300.CR3", "A_301.CR3"}

    review = (tmp_path / "Report card.md").read_text()
    assert "A_1" not in review and "Shoot" not in review  # no file or session names: safe to hand over
    assert "| missed focus | 5 | 4 | 1 | 1 |" in review
    assert "### `focus.eye_reject_below` = 150" in review and "**Suggest 120** (looser)" in review
    assert "in 1 he used a different frame than her keeper" in review
    frames = list(csv.DictReader(open(tmp_path / "Reports" / "Shoot Capture 2026-12-10 1900" / "report-card.csv", encoding="utf-8-sig")))
    assert len(frames) == 15 and {"file": "A_102.CR3", "outcome": "used", "final": "yes"}.items() <= frames[8].items()


def test_an_unchanged_session_is_not_sent_twice_and_a_change_sends_only_the_change(tmp_path):
    seen_path = session(tmp_path)
    run(tmp_path)
    run(tmp_path, AT.replace(hour=19))
    assert len(inbox_files(tmp_path)) == 1
    seen = json.loads(seen_path.read_text())
    seen["Capture"]["v0"]["rating"] = 0  # he takes back one more of her stars
    seen_path.write_text(json.dumps(seen))
    run(tmp_path, AT.replace(hour=20))
    newest = json.loads(inbox_files(tmp_path)[-1].read_text())
    assert [a["item"] for a in newest["actions"]] == ["A_000.CR3"]


def test_a_switched_off_kind_writes_nothing(tmp_path):
    session(tmp_path)
    e = env(tmp_path)
    assert rc.switch("overrules", False, e) == "overrules is off."
    assert "off  Overrules" in rc.kinds_text(e)
    run(tmp_path)
    got = json.loads(inbox_files(tmp_path)[0].read_text())
    assert got["actions"] == [] and got["notes"]
    assert rc.switch("nope", False, e).startswith("No kind called nope")


def test_mother_missing_changes_nothing(tmp_path):
    session(tmp_path)
    e = env(tmp_path)
    (tmp_path / "connected").write_text("not a folder")  # her folder can't be made
    said = rc.run(tmp_path / "Reports", tmp_path / "seen.json", SETTINGS, "x", tmp_path / "Report card.md", e, lambda: AT)
    assert said.startswith("1 session rated") and (tmp_path / "Report card.md").exists()


def test_a_stricter_line_is_suggested_when_he_drops_her_soft_stars(tmp_path):
    rows = [row(f"S_{i}.CR3", "1 star", eye=360 + i) for i in range(5)] + [row(f"K_{i}.CR3", "1 star", eye=900) for i in range(5)]
    write_report(tmp_path / "Reports" / "Soft 2026-12-11 1000", rows)
    variants = {f"S{i}": {"name": f"S_{i}.CR3", "rating": 0, "color": 0} for i in range(5)}
    variants.update({f"K{i}": {"name": f"K_{i}.CR3", "rating": 2, "color": 0} for i in range(5)})
    (tmp_path / "seen.json").write_text(json.dumps({"C": variants}))
    run(tmp_path)
    review = (tmp_path / "Report card.md").read_text()
    assert "### `focus.eye_review_below` = 350" in review and "(stricter): 5 frames would match his stars better, 0 worse" in review


def test_command_line(tmp_path, monkeypatch, capsys):
    import report_card as cli
    session(tmp_path)
    monkeypatch.setenv("BRAIN_CONNECTED_DIR", str(tmp_path / "connected"))
    monkeypatch.setenv("SHAKUSKY_SKILLS_DIR", str(tmp_path / "skills"))
    assert cli.main(["--reports", str(tmp_path / "Reports"), "--seen", str(tmp_path / "seen.json"),
                     "--settings", str(tmp_path / "none.toml"), "--review", str(tmp_path / "r.md")]) == 0
    assert "1 session rated" in capsys.readouterr().out and (tmp_path / "r.md").exists()
    assert cli.main(["kinds"]) == 0 and "Agreement" in capsys.readouterr().out
