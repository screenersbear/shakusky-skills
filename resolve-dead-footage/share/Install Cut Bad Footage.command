#!/bin/bash
# Installs "Cut Bad Footage from Timeline", "Make Vertical Timeline", "Make Highlight Reel" and
# "Cut Dead Air from Timeline" into DaVinci Resolve's Workspace > Scripts menu.
# Safe to run again to update; an existing settings.txt is kept.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
tool="$HOME/Library/Application Support/Dead Footage Tools"
scripts="$HOME/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Utility"

mkdir -p "$tool" "$scripts"
cp "$here/files/deadfootage" "$tool/deadfootage"
chmod +x "$tool/deadfootage"
# macOS flags downloaded files; clear it on the helper so Resolve is allowed to run it.
xattr -d com.apple.quarantine "$tool/deadfootage" 2>/dev/null || true
[ -f "$tool/settings.txt" ] || cp "$here/files/settings.txt" "$tool/settings.txt"
cp "$here/files/Cut Bad Footage from Timeline.lua" "$here/files/Make Vertical Timeline.lua" \
    "$here/files/Make Highlight Reel.lua" "$here/files/Cut Dead Air from Timeline.lua" "$scripts/"

echo
echo "Installed. In DaVinci Resolve: Workspace > Scripts > Cut Bad Footage from Timeline"
echo "                                Workspace > Scripts > Make Vertical Timeline"
echo "                                Workspace > Scripts > Make Highlight Reel"
echo "                                Workspace > Scripts > Cut Dead Air from Timeline"
echo "You can close this window."
