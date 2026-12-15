import json
import shutil

from test_report_card import env, row, write_report

from cullassist import report_card as rc
from cullassist import settings as settings_module
from cullassist import tuning


def values(path):
    loaded, warnings = settings_module.load(path)
    assert warnings == []  # the file it wrote still reads cleanly
    return {name: vars(section) for name, section in vars(loaded).items()}


def shoot(tmp_path, folder, prefix, used_eyes):
    """Purples for missed focus that he used anyway, plus a few he left."""
    rows = [row(f"{prefix}_{i}.CR3", "purple", f"Missed focus on the face (eye sharpness {e})", eye=e) for i, e in enumerate(used_eyes)]
    rows += [row(f"{prefix}_L{i}.CR3", "purple", "Missed focus on the face (eye sharpness 60)", eye=60) for i in range(3)]
    write_report(tmp_path / "Reports" / folder, rows)
    seen_path = tmp_path / "seen.json"
    seen = json.loads(seen_path.read_text()) if seen_path.exists() else {}
    seen[folder] = {r["file"]: {"name": r["file"], "rating": 2 if "_L" not in r["file"] else 0, "color": 0} for r in rows}
    seen_path.write_text(json.dumps(seen))


def run(tmp_path, toml):
    return rc.run(tmp_path / "Reports", tmp_path / "seen.json", values(toml), "settings.toml", tmp_path / "Report card.md",
                  env(tmp_path), tune_path=toml)


def setup(tmp_path):
    toml = tmp_path / "settings.toml"
    shutil.copyfile(settings_module.DEFAULTS_FILE, toml)
    return toml


def test_it_tunes_a_small_step_once_per_new_session_and_can_be_undone(tmp_path):
    toml = setup(tmp_path)
    shoot(tmp_path, "One 2026-12-10 1900", "A", [136, 138, 140, 142, 144, 146])
    said = run(tmp_path, toml)
    assert "Tuned itself: focus.eye_reject_below 150 → 135." in said
    text = toml.read_text()
    assert "eye_reject_below = 135     # REJECT: the eyes are clearly out of focus" in text  # comment kept
    assert values(toml)["focus"]["eye_reject_below"] == 135
    assert len(list((tmp_path / "settings history").glob("settings *.toml"))) == 1
    assert "`focus.eye_reject_below` 150 → 135" in (tmp_path / "Tuning log.md").read_text()
    assert "## Tuned itself this time" in (tmp_path / "Report card.md").read_text()
    handed = [json.loads(p.read_text()) for p in sorted((tmp_path / "connected" / "inbox").iterdir())]
    assert any(n["id"] == "report-card:tuned:focus.eye_reject_below" for h in handed for n in h["notes"])

    assert "Tuned itself" not in run(tmp_path, toml)  # same sessions: no more nudging
    assert values(toml)["focus"]["eye_reject_below"] == 135

    shoot(tmp_path, "Two 2026-12-12 1900", "B", [122, 124, 126, 128, 130, 132])
    assert "eye_reject_below 135 → 122" in run(tmp_path, toml)  # a new session: one more step at most

    own = rc._brain.own_dir(rc.APP_ID, env(tmp_path))
    assert tuning.undo(toml, own).startswith("Settings put back")
    assert values(toml)["focus"]["eye_reject_below"] == 135
    assert "undone" in (tmp_path / "Tuning log.md").read_text()


def test_too_little_evidence_changes_nothing(tmp_path):
    toml = setup(tmp_path)
    before = toml.read_text()
    shoot(tmp_path, "One 2026-12-10 1900", "A", [140, 142, 144])
    assert "Tuned itself" not in run(tmp_path, toml)
    assert toml.read_text() == before and not (tmp_path / "settings history").exists()


def test_switched_off_it_only_suggests(tmp_path):
    toml = setup(tmp_path)
    before = toml.read_text()
    own = rc._brain.own_dir(rc.APP_ID, env(tmp_path))
    assert tuning.set_auto(own, False).startswith("Self-tuning is off")
    shoot(tmp_path, "One 2026-12-10 1900", "A", [136, 138, 140, 142, 144, 146])
    run(tmp_path, toml)
    assert toml.read_text() == before


def test_set_value_keeps_layout_and_adds_missing_lines():
    text = "[focus]\n# note\neye_reject_below = 150 # why\n\n[eyes]\nclosed_below = 0.15\n"
    assert tuning.set_value(text, "focus", "eye_reject_below", 135) == text.replace("150", "135")
    assert tuning.set_value(text, "eyes", "closed_below", 0.12).endswith("closed_below = 0.12\n")
    assert "[focus]\neye_review_below = 300\n# note" in tuning.set_value(text, "focus", "eye_review_below", 300)
    assert tuning.set_value(text, "misfires", "gap_stops", 2.25).endswith("[misfires]\ngap_stops = 2.25\n")
    assert tuning.same_kind(150, 135.4) == 135 and tuning.same_kind(0.15, 0.135) == 0.14


def test_nothing_to_undo(tmp_path):
    assert tuning.undo(setup(tmp_path), str(tmp_path)) == "Nothing to undo."
