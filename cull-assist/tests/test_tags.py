import shutil
import subprocess

import pytest
from conftest import shot

from cullassist import tags


def sample_shots():
    keep = shot("best.CR2")
    keep["burst"], keep["keep"] = "Burst 01", True
    dupe = shot("dupe.CR2")
    dupe["burst"] = "Burst 01"
    closed = shot("closed.CR2")
    closed["scores"]["eyes_closed"] = True
    maybe = shot('odd "name".CR2', "REVIEW")
    maybe["reasons"] = ["Borderline focus on the face (eye sharpness 300)"]
    bad = shot("bad.CR2", "REJECT")
    bad["reasons"] = ["Flash misfire"]
    return [bad, maybe, keep, dupe, closed, shot("fine.CR2"), shot("gone.CR2", "SKIPPED")]


def test_marks_follow_his_rating_guide():
    shots = sample_shots()
    assert [tags.tag_for(s) for s in shots] == [tags.PURPLE, tags.ORANGE, 0, tags.BLUE, tags.PURPLE, 0, 0]
    assert [tags.star_for(s) for s in shots] == [0, 0, 1, 0, 0, 1, 0]
    assert [tags.mark_for(s) for s in shots] == ["purple", "orange", "1 star", "blue", "purple", "1 star", ""]
    keepers = tags.keepers_of(shots)
    assert keepers == {"Burst 01": "best.CR2"}
    assert [tags.why_for(s, keepers) for s in shots] == [
        "Flash misfire", "Maybe: Borderline focus on the face (eye sharpness 300)", "Usable",
        "Near-duplicate in Burst 01; she would keep best.CR2", "Eyes closed", "Usable", ""]
    assert tags.why_for(dict(shot("x"), burst="Burst 02"), {}) == "Near-duplicate in Burst 02; no usable shot in it"


def test_never_red_or_yellow_and_never_more_than_one_star():
    for s in sample_shots():
        assert tags.tag_for(s) not in tags.HIS and tags.star_for(s) in (0, 1)
    assert (tags.RED, tags.YELLOW) == (1, 3) and set(tags.TAG_NAMES) == {0, tags.ORANGE, tags.BLUE, tags.PURPLE}


def test_script_lists_names_by_mark_with_only_our_earlier_colours_and_escapes_quotes():
    shots = sample_shots()
    state = {"/photos/fine.CR2": tags.GREEN, "/photos/bad.CR2": tags.RED, "/photos/dupe.CR2": tags.YELLOW,
             "/photos/closed.CR2": tags.BLUE}
    text = tags.build_script(shots, "capture", state)
    assert 'property collectionID : "capture"' in text
    assert 'property starNames : {"best.CR2", "fine.CR2"}' in text
    assert 'property purpleNames : {"bad.CR2", "closed.CR2"}' in text
    assert 'property orangeNames : {"odd \\"name\\".CR2"}' in text
    assert 'property blueNames : {"dupe.CR2"}' in text
    # An older run's red and yellow are never handed over as ours: Capture One leaves them as they are.
    assert 'property oldGreen : {"fine.CR2"}' in text and 'property oldBlue : {"closed.CR2"}' in text
    assert "bad.CR2" not in text.split("property oldOrange")[1].split("property keywordParent")[0]
    assert 'property keywordParent : "Cull Assist"' in text
    assert "«" not in text
    assert "set color tag of variant id vid of theCollection to want" in text
    # Stars: only 1, only where there were none.
    assert "if (item i of currentStars) is 0 then" in text and "set rating of variant id vid of theCollection to 1" in text
    assert "to 2" not in text and "to 3" not in text and "make new keyword" not in text


@pytest.mark.skipif(not shutil.which("osacompile"), reason="needs macOS")
def test_generated_script_compiles(tmp_path):
    path = tags.write_script(sample_shots(), "capture", tmp_path / "tags.applescript")
    done = subprocess.run(["osacompile", "-o", str(tmp_path / "t.scpt"), str(path)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


def test_output_is_parsed_and_state_remembers_only_our_colours():
    shots = sample_shots()
    out = "SUMMARY\t4\t2\t1\t1\t2\t3\nSET\tbad.CR2\t7\nSET\tfine.CR2\t0\nLEFT\tclosed.CR2\nSTAR\tbest.CR2\nnoise"
    summary, changes, left, stars = tags.parse_output(out)
    assert summary == {"matched": 4, "set": 2, "cleared": 1, "left": 1, "stars": 2, "keywords_removed": 3}
    assert changes == {"bad.CR2": 7, "fine.CR2": 0} and left == ["closed.CR2"] and stars == ["best.CR2"]
    state = {"/photos/fine.CR2": 4, "/photos/closed.CR2": 7, "/photos/dupe.CR2": 5, "/photos/odd \"name\".CR2": 3}
    tags.update_state(state, shots, changes, left)
    assert state == {"/photos/bad.CR2": 7, "/photos/dupe.CR2": 5}


def test_state_files_round_trip(tmp_path, monkeypatch):
    monkeypatch.setattr(tags, "STATE_FILE", tmp_path / "state.json")
    assert tags.load_state() == {}
    tags.save_state({"/a.CR2": 7})
    assert tags.load_state() == {"/a.CR2": 7}
    stars = tmp_path / "stars.json"
    assert tags.remember_stars(["fine.CR2"], sample_shots(), stars) == {"/photos/fine.CR2": True}
    assert tags.remember_stars(["best.CR2"], sample_shots(), stars) == {"/photos/fine.CR2": True, "/photos/best.CR2": True}


def test_apply_runs_the_script_and_saves_state(tmp_path, monkeypatch):
    monkeypatch.setattr(tags, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(tags, "STARS_FILE", tmp_path / "stars.json")
    script = tmp_path / "fake.applescript"
    script.write_text('return "SUMMARY" & tab & 2 & tab & 1 & tab & 0 & tab & 0 & tab & 1 & tab & 0 & linefeed & '
                      '"SET" & tab & "bad.CR2" & tab & 7 & linefeed & "STAR" & tab & "fine.CR2"')
    assert tags.apply(script, sample_shots()) == {"matched": 2, "set": 1, "cleared": 0, "left": 0, "stars": 1,
                                                  "keywords_removed": 0}
    assert tags.load_state() == {"/photos/bad.CR2": 7}
    assert tags.load_state(tmp_path / "stars.json") == {"/photos/fine.CR2": True}
    script.write_text('error "Capture One is not open"')
    with pytest.raises(RuntimeError, match="not open"):
        tags.apply(script, sample_shots())
