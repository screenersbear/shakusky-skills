# shakusky skills: notes for Claude

Scripts that work beside Mother and write lesson notes to her inbox (see README for each folder and the
rules every piece keeps). Public repo: code only, nothing that talks to the internet or an AI company.

## Checks from a cloud session (Linux)

    (cd capture-one && python3 -m pytest -q tests)
    (cd resolve && python3 -m pytest -q tests)
    (cd cull-assist && python3 -m venv /tmp/ca && /tmp/ca/bin/pip install -r requirements.txt \
       && /tmp/ca/bin/python -m pytest -q tests)

On Linux, two Cull Assist tests fail by design: they need ExifTool and `osascript` (Mac). Everything
else should pass.

## Stays on the Mac

Running anything inside Capture One or DaVinci Resolve, `install.sh` scripts, and the Swift helper in
`resolve-dead-footage/analyzer`. The code can still be edited and logic-tested remotely.

Cloud sessions are the backup for when the Mac is off.
