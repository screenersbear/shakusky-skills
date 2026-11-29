"""Small macOS helpers: popups, opening files, and making sure only one check runs at once.
Messages are popups rather than notifications: notifications can be switched off or hidden by a Focus."""

import os
import subprocess
from pathlib import Path

LOCK_FILE = Path.home() / "Library" / "Application Support" / "Cull Assist" / "running.pid"
POPUP_SCRIPT = Path(__file__).with_name("popup.applescript")


def popup(title, message, button="", path=""):
    """Shows a popup without waiting for it to be closed. With a button name, that button opens
    `path`."""
    subprocess.Popen(["osascript", str(POPUP_SCRIPT), str(title), str(message), button, str(path)],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


def open_file(path):
    subprocess.run(["open", str(path)], check=False)


def take_lock():
    """True when this run may go ahead; False when another check is still running."""
    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    try:
        pid = int(LOCK_FILE.read_text().strip())
        os.kill(pid, 0)
        if pid != os.getpid():
            return False
    except (OSError, ValueError):
        pass  # no lock, or a stale one from a run that ended
    LOCK_FILE.write_text(str(os.getpid()))
    return True


def release_lock():
    try:
        if LOCK_FILE.read_text().strip() == str(os.getpid()):
            LOCK_FILE.unlink()
    except OSError:
        pass
