import shutil
import subprocess

import pytest
from conftest import shot

from cullassist import tags


def sample_shots():
    best = shot("best.CR2")
    best["only_keep"], best["keywords"] = True, ["Burst 01"]
    busy = shot("busy.CR2", "REVIEW")
    busy["keywords"] = ["Eyes closed", "Burst 01"]
    return [shot("bad.CR2", "REJECT"), shot('odd "name".CR2', "REVIEW"), best, busy, shot("fine.CR2")]


def test_colours_follow_the_verdict_and_green_marks_a_bursts_only_keep():
    assert [tags.tag_for(s) for s in sample_shots()] == [tags.RED, tags.YELLOW, tags.GREEN, tags.YELLOW, 0]


def test_script_lists_names_by_colour_with_earlier_tags_and_escapes_quotes():
    shots = sample_shots()
    state = {"/photos/fine.CR2": tags.GREEN, "/photos/bad.CR2": tags.RED}
    text = tags.build_script(shots, "capture", state)
    assert 'property collectionID : "capture"' in text
    assert 'property redNames : {"bad.CR2"}' in text
    assert 'property yellowNames : {"busy.CR2", "odd \\"name\\".CR2"}' in text
    assert 'property greenNames : {"best.CR2"}' in text
    assert 'property oldGreen : {"fine.CR2"}' in text and 'property oldRed : {"bad.CR2"}' in text
    assert 'property keywordParent : "Cull Assist"' in text
    assert 'property wantedKeywordText : "\\nbest.CR2\\tBurst 01\\nbusy.CR2\\tEyes closed|Burst 01\\n"' in text
    assert "«" not in text


@pytest.mark.skipif(not shutil.which("osacompile"), reason="needs macOS")
def test_generated_script_compiles(tmp_path):
    path = tags.write_script(sample_shots(), "capture", tmp_path / "tags.applescript")
    done = subprocess.run(["osacompile", "-o", str(tmp_path / "t.scpt"), str(path)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


def test_output_is_parsed_and_state_remembers_only_our_tags():
    shots = sample_shots()
    out = "SUMMARY\t4\t2\t1\t1\t5\t3\nSET\tbad.CR2\t1\nSET\tfine.CR2\t0\nLEFT\tbusy.CR2\nnoise"
    summary, changes, left = tags.parse_output(out)
    assert summary == {"matched": 4, "set": 2, "cleared": 1, "left": 1, "keywords_added": 5, "keywords_removed": 3}
    assert changes == {"bad.CR2": 1, "fine.CR2": 0} and left == ["busy.CR2"]
    state = {"/photos/fine.CR2": 4, "/photos/busy.CR2": 3, "/photos/best.CR2": 4}
    tags.update_state(state, shots, changes, left)
    assert state == {"/photos/bad.CR2": 1, "/photos/best.CR2": 4}


def test_state_file_round_trip(tmp_path, monkeypatch):
    monkeypatch.setattr(tags, "STATE_FILE", tmp_path / "state.json")
    assert tags.load_state() == {}
    tags.save_state({"/a.CR2": 1})
    assert tags.load_state() == {"/a.CR2": 1}


def test_apply_runs_the_script_and_saves_state(tmp_path, monkeypatch):
    monkeypatch.setattr(tags, "STATE_FILE", tmp_path / "state.json")
    script = tmp_path / "fake.applescript"
    script.write_text('return "SUMMARY" & tab & 1 & tab & 1 & tab & 0 & tab & 0 & tab & 2 & tab & 0 & linefeed & '
                      '"SET" & tab & "bad.CR2" & tab & 1')
    assert tags.apply(script, sample_shots()) == {"matched": 1, "set": 1, "cleared": 0, "left": 0,
                                                  "keywords_added": 2, "keywords_removed": 0}
    assert tags.load_state() == {"/photos/bad.CR2": 1}
    script.write_text('error "Capture One is not open"')
    with pytest.raises(RuntimeError, match="not open"):
        tags.apply(script, sample_shots())
