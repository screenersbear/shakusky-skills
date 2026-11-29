#!/bin/bash
# Installs or updates "Notes for Mother" in Capture One's Scripts menu. Safe to run again.
#
#   ~/Library/Application Support/shakusky-skills/capture-one   the helper, what it saw last, your switches
#   ~/Library/Scripts/Capture One Scripts/Notes for Mother.scpt the menu item
#
# Nothing needs an admin password. To remove it, delete those two.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
SUP="$HOME/Library/Application Support/shakusky-skills"
SCRIPTS="$HOME/Library/Scripts/Capture One Scripts"
mkdir -p "$SUP/capture-one" "$SCRIPTS"
cp -- "$HERE/../shared/brain_inbox.py" "$SUP/capture-one/brain_inbox.py"
cp -- "$HERE/capture_one_brain.py" "$SUP/capture-one/capture_one_brain.py"
osacompile -o "$SCRIPTS/Notes for Mother.scpt" "$HERE/capture-one-brain.applescript"
echo "Installed. In Capture One: Scripts > Notes for Mother (it reads only; run it after a cull or an edit pass)."
echo "What it records, and the switches: python3 \"$SUP/capture-one/capture_one_brain.py\" kinds"
