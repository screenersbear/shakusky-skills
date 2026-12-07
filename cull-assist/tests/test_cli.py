import os

import pytest
from conftest import shot

import cull_assist
from cullassist import macos, session, tags


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    """Reports, lock, tag memory and notifications all kept inside tmp_path."""
    monkeypatch.setattr(cull_assist, "REPORTS_DIR", tmp_path / "Reports")
    monkeypatch.setattr(macos, "LOCK_FILE", tmp_path / "running.pid")
    monkeypatch.setattr(tags, "STATE_FILE", tmp_path / "state.json")
    opened, popups = [], []
    monkeypatch.setattr(macos, "popup", lambda title, message, button="", path="": popups.append((title, message, button, path)))
    monkeypatch.setattr(macos, "open_file", opened.append)
    monkeypatch.setattr(cull_assist.exif, "find_exiftool", lambda: "exiftool")
    photos = tmp_path / "Capture"
    photos.mkdir()
    for i in range(3):
        (photos / f"IMG_{i}.CR2").write_bytes(b"x")
    return {"tmp": tmp_path, "photos": photos, "opened": opened, "popups": popups}


def fake_build(paths, config, exiftool, log):
    log("fake")
    verdicts = ["REJECT", "REVIEW", "KEEP"]
    return [shot(p.name, verdicts[i % 3], path=p) for i, p in enumerate(paths)]


def test_needs_exactly_one_source():
    with pytest.raises(SystemExit):
        cull_assist.parse_args([])
    with pytest.raises(SystemExit):
        cull_assist.parse_args(["folder", "--files-from", "list"])


def test_sample_run_writes_the_report_and_opens_the_sheet(sandbox, monkeypatch, config):
    monkeypatch.setattr(session, "build_shots", fake_build)
    settings_file = sandbox["tmp"] / "settings.toml"
    settings_file.write_text("[sample]\nsize = 2\nruns = 1\nmystery = 1\n", encoding="utf-8")
    code = cull_assist.main([str(sandbox["photos"]), "--sample", "--settings", str(settings_file), "--notify"])
    assert code == 0
    report = next((sandbox["tmp"] / "Reports").iterdir())
    assert " Capture " in report.name and report.name.endswith(" sample")
    for name in ["report.csv", "contact_sheet.html", "Apply marks.applescript"]:
        assert (report / name).exists()
    assert sandbox["opened"] == [report / "contact_sheet.html"]
    title, message, button, _ = sandbox["popups"][0]
    assert title == "Cull Assist sample is ready: 2 shots" and button == ""
    assert "Purple 1: misfire." in message and "Orange 1: maybe." in message and "1 star 0: usable" in message and "Took " in message
    assert "Red" not in message and "Yellow" not in message and "keyword" not in message.lower()
    assert not macos.LOCK_FILE.exists()


def test_full_run_from_a_list_applies_tags(sandbox, monkeypatch, config):
    monkeypatch.setattr(session, "build_shots", fake_build)
    applied = []
    monkeypatch.setattr(tags, "apply", lambda script, shots: applied.append(script) or
                        {"matched": 0, "set": 2, "cleared": 0, "left": 1, "stars": 3, "keywords_removed": 1})
    listing = sandbox["tmp"] / "list.txt"
    listing.write_text("\n".join(str(p) for p in sorted(sandbox["photos"].iterdir())) + "\n", encoding="utf-8")
    args = ["--files-from", str(listing), "--name", "Lindsey: Capture", "--apply-tags", "--notify",
            "--collection-id", "capture", "--settings", str(sandbox["tmp"] / "none.toml")]
    assert cull_assist.main(args) == 0
    assert applied and "Lindsey- Capture" in str(applied[0].parent.name)
    title, message, button, path = sandbox["popups"][0]
    assert title == "Cull Assist is done: 3 shots" and message.startswith("Lindsey: Capture\n\n1 star 1: usable")
    assert "Your stars and your red and yellow are never changed." in message
    assert button == "Open Contact Sheet" and path.name == "contact_sheet.html"
    assert "1 star on 3 shots; colour changed on 2." in message and "1 old Cull Assist keywords taken off." in message
    assert "1 kept your own colour" in message and "No matching" in message
    assert sandbox["opened"] == []


def test_failures_and_busy_runs_are_reported(sandbox, monkeypatch):
    empty = sandbox["tmp"] / "empty"
    empty.mkdir()
    assert cull_assist.main([str(empty), "--notify", "--settings", str(sandbox["tmp"] / "x.toml")]) == 1
    title, message, button, path = sandbox["popups"][-1]
    assert title == "Cull Assist stopped" and message.startswith("No photos found")
    assert button == "Open Log" and path == cull_assist.LOG_FILE
    macos.LOCK_FILE.write_text(str(os.getppid()))
    assert cull_assist.main([str(empty), "--notify"]) == 1
    assert sandbox["popups"][-1][0] == "Cull Assist is already running"


def test_report_folders_never_collide(sandbox):
    first = cull_assist.report_folder("a/b", False)
    second = cull_assist.report_folder("a/b", False)
    assert first != second and first.name.startswith("a-b ") and second.name.endswith("(2)")


def test_lock_is_taken_released_and_stale_locks_ignored(sandbox):
    assert macos.take_lock() and macos.LOCK_FILE.read_text() == str(os.getpid())
    assert macos.take_lock()  # our own lock
    macos.release_lock()
    assert not macos.LOCK_FILE.exists()
    macos.LOCK_FILE.write_text("999999")  # a run that ended without cleaning up
    assert macos.take_lock()
    macos.release_lock()
    macos.release_lock()  # nothing left to release


def test_how_long_reads_in_seconds_then_minutes():
    assert cull_assist.how_long(8.2) == "8 seconds"
    assert cull_assist.how_long(132) == "2 minutes"


def test_popups_go_through_their_script_without_waiting(monkeypatch):
    calls = []
    monkeypatch.setattr(macos.subprocess, "Popen", lambda args, **kw: calls.append((args, kw)))
    macos.popup("Done", "41 red", "Open Contact Sheet", "/r/contact_sheet.html")
    assert calls[0][0] == ["osascript", str(macos.POPUP_SCRIPT), "Done", "41 red", "Open Contact Sheet",
                           "/r/contact_sheet.html"]
    assert calls[0][1]["start_new_session"] is True  # never waits for the popup to be closed


def test_colour_key_explains_every_count():
    tally = {"STAR": 1210, "ORANGE": 101, "PURPLE": 418, "BLUE": 190, "BURSTS": 145}
    key = cull_assist.colour_key(tally)
    assert key[0].startswith("1 star 1,210: usable") and key[1].startswith("Orange 101: maybe")
    assert key[2].startswith("Purple 418: misfire") and "145 bursts" in key[3] and key[3].startswith("Blue 190")
    assert not any(line.startswith(("Red", "Yellow", "Green")) for line in key)


def test_log_to_file_sends_its_output_to_the_log(tmp_path, monkeypatch):
    moved = []
    out = cull_assist.to_log(tmp_path / "Logs" / "Cull Assist.log", lambda fd, to: moved.append(to))
    assert moved == [1, 2] and out.name.endswith("Cull Assist.log")
    out.close()
    monkeypatch.setattr(cull_assist, "LOG_FILE", tmp_path / "x.log")
    monkeypatch.setattr(cull_assist, "to_log", lambda path: moved.append(path))
    monkeypatch.setattr(cull_assist.macos, "take_lock", lambda: False)
    assert cull_assist.main(["folder", "--log-to-file"]) == 1
    assert moved[-1] == tmp_path / "x.log"
    assert cull_assist.parse_args(["f"]).log_to_file is False
