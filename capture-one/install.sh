#!/bin/bash
# Installs or updates "Notes for Mother" for Capture One. Safe to run again.
#
#   ~/Library/Application Support/shakusky-skills/capture-one   the helper, what it saw last, your switches
#   ~/Library/Scripts/Capture One Scripts/Notes for Mother.scpt the menu item (run it by hand any time)
#   ~/Library/LaunchAgents/<LABEL>.plist                         runs it on its own while Capture One is open
#
# Nothing needs an admin password. To remove it all, run: bash install.sh remove
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
SUP="$HOME/Library/Application Support/shakusky-skills"
SCRIPTS="$HOME/Library/Scripts/Capture One Scripts"
LABEL="com.shakusky-skills.capture-one-notes"
AGENT="$HOME/Library/LaunchAgents/$LABEL.plist"
DOMAIN="gui/$(id -u)"

if [ "${1:-}" = "remove" ]; then
  launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
  rm -f -- "$AGENT" "$SCRIPTS/Notes for Mother.scpt"
  echo "Removed. What it saw last stays in $SUP/capture-one (delete that folder too if you like)."
  exit 0
fi

mkdir -p "$SUP/capture-one" "$SCRIPTS" "$HOME/Library/LaunchAgents"
cp -- "$HERE/../shared/brain_inbox.py" "$SUP/capture-one/brain_inbox.py"
cp -- "$HERE/capture_one_brain.py" "$HERE/capture_one_auto.py" "$HERE/auto-tick.sh" "$SUP/capture-one/"
chmod +x "$SUP/capture-one/auto-tick.sh"
osacompile -o "$SCRIPTS/Notes for Mother.scpt" "$HERE/capture-one-brain.applescript"

# The agent: every minute, in the background, at low priority. auto-tick.sh does nothing unless Capture One is open.
cat > "$AGENT" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array><string>/bin/sh</string><string>$SUP/capture-one/auto-tick.sh</string></array>
  <key>StartInterval</key><integer>60</integer>
  <key>RunAtLoad</key><true/>
  <key>ProcessType</key><string>Background</string>
  <key>LowPriorityIO</key><true/>
  <key>Nice</key><integer>10</integer>
  <key>StandardOutPath</key><string>/dev/null</string>
  <key>StandardErrorPath</key><string>/dev/null</string>
</dict>
</plist>
PLIST
launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
launchctl bootstrap "$DOMAIN" "$AGENT"

echo "Installed. Notes for Mother now runs on its own every 5 minutes while Capture One is open, and does nothing"
echo "while it is closed. Capture One's Scripts > Notes for Mother still runs it by hand. It reads only."
echo ""
echo "One macOS permission, once: the first time it runs while Capture One is open, macOS asks whether"
echo "\"osascript\" may control \"Capture One\". Click OK. It never asks again, and nothing else pops up."
echo ""
echo "Switch it off or change how often: Mother > Settings > Learning, or"
echo "  python3 \"$SUP/capture-one/capture_one_brain.py\" auto off"
echo "  python3 \"$SUP/capture-one/capture_one_brain.py\" auto on 10"
echo "What it records, and the switches: python3 \"$SUP/capture-one/capture_one_brain.py\" kinds"
