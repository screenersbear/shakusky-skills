#!/bin/bash
# Installs or updates the Terminal scripts into ~/bin. Safe to run again. Nothing needs an admin password.
#
#   ~/bin/purge-mockups.mjs   lists every app's mockup rounds older than N days (30 unless you say) with their sizes,
#                             and moves them to the Trash only after you type yes. Run: node ~/bin/purge-mockups.mjs
#
# The source lives here (moved from ~/bin on 2026-12-02, App Hub Build 10); ~/bin keeps the copy that runs.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$HOME/bin"
cp -- "$HERE/purge-mockups.mjs" "$HOME/bin/purge-mockups.mjs"
chmod +x "$HOME/bin/purge-mockups.mjs"
echo "Installed ~/bin/purge-mockups.mjs"
