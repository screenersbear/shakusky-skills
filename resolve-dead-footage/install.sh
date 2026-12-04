#!/bin/bash
# Installs "Cut Bad Footage from Timeline" into DaVinci Resolve's Workspace > Scripts menu.
# Needs Apple's Command Line Tools (for swiftc). Safe to run again after changes;
# an existing settings.txt is kept so your tweaks survive.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
tool="$HOME/Library/Application Support/Dead Footage Tools"
scripts="$HOME/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Utility"

mkdir -p "$tool" "$scripts"
swiftc -O -swift-version 5 "$here/analyzer/"*.swift -o "$tool/deadfootage"
[ -f "$tool/settings.txt" ] || cp "$here/settings.txt" "$tool/settings.txt"
cp "$here/Cut Bad Footage from Timeline.lua" "$here/Make Vertical Timeline.lua" "$here/Make Highlight Reel.lua" \
    "$here/Cut Dead Air from Timeline.lua" "$scripts/"

echo "Installed. In Resolve: Workspace > Scripts > Cut Bad Footage from Timeline / Make Vertical Timeline / Make Highlight Reel / Cut Dead Air from Timeline"
