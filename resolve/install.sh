#!/bin/bash
# Installs or updates "resolve-brain" in DaVinci Resolve's Workspace > Scripts > Utility menu. Safe to run again.
#
#   ~/Library/Application Support/shakusky-skills                     brain_inbox.py (shared), and resolve/ (what it saw last, your switches)
#   ~/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Utility/resolve-brain.py   the menu item
#
# Nothing needs an admin password. Restart Resolve once to see it in the menu. To remove it, delete the menu item.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
SUP="$HOME/Library/Application Support/shakusky-skills"
MENU="$HOME/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Utility"
mkdir -p "$SUP" "$MENU"
cp -- "$HERE/../shared/brain_inbox.py" "$SUP/brain_inbox.py"
cp -- "$HERE/resolve_brain.py" "$MENU/resolve-brain.py"
echo "Installed. In Resolve: Workspace > Scripts > Utility > resolve-brain (it reads only)."
echo "What it records, and the switches: python3 \"$MENU/resolve-brain.py\" kinds"
