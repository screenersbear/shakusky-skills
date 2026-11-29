"""The Scripts menu launcher must stay the same file from run to run."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

LAUNCHER = Path(__file__).resolve().parent.parent / "capture_one" / "launcher.applescript"


def test_run_handler_keeps_no_variables():
    # AppleScript saves a run handler's variables back into the .scpt file, so the
    # run handler only calls the handler that does the work.
    source = LAUNCHER.read_text()
    body = re.search(r"^on run\n(.*?)^end run", source, re.S | re.M).group(1)
    assert body.strip() == "startCheck()"
    assert "\non startCheck()\n" in source and "\nend startCheck" in source


@pytest.mark.skipif(not shutil.which("osacompile"), reason="needs macOS")
@pytest.mark.parametrize("mode", ["true", "false"])
def test_launcher_compiles(tmp_path, mode):
    source = tmp_path / "launcher.applescript"
    source.write_text(LAUNCHER.read_text().replace("«SAMPLE_MODE»", mode))
    done = subprocess.run(["osacompile", "-o", str(tmp_path / "launcher.scpt"), str(source)],
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr


@pytest.mark.skipif(not shutil.which("osacompile"), reason="needs macOS")
def test_popup_script_compiles(tmp_path):
    source = LAUNCHER.parent.parent / "cullassist" / "popup.applescript"
    done = subprocess.run(["osacompile", "-o", str(tmp_path / "s.scpt"), str(source)], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
