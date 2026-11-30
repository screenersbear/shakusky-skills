#!/bin/sh
# Notes for Mother, on its own: launchd runs this every minute (install.sh). When Capture One is not open and no
# session was open at the last tick, it stops here, before any Python starts: nothing is read and nothing is written.
DIR="$(cd "$(dirname "$0")" && pwd)"
if ! /usr/bin/pgrep -xq "Capture One" && [ ! -e "$DIR/session-open" ]; then exit 0; fi
exec /usr/bin/nice -n 10 /usr/bin/python3 "$DIR/capture_one_auto.py" tick
