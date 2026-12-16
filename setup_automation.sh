#!/bin/bash
# NEMT Ride Risk AI - one-time automation setup for macOS
#   bash setup_automation.sh            -> turn automation ON
#   bash setup_automation.sh --remove   -> turn automation OFF
#
# Sets up two background jobs (macOS LaunchAgents):
#   1. Every time a new RouteGenie export lands in Downloads,
#      run tomorrow_calls.py and iMessage the call list.
#   2. Every Monday 8:00 AM, run check_accuracy.py and iMessage the results.

FOLDER="$(cd "$(dirname "$0")" && pwd)"
PY="$(command -v python3)"
AGENTS="$HOME/Library/LaunchAgents"
CALLS="com.rideriskai.ridecalls"
ACC="com.rideriskai.rideaccuracy"

mkdir -p "$AGENTS"
launchctl bootout "gui/$(id -u)/$CALLS" 2>/dev/null
launchctl bootout "gui/$(id -u)/$ACC" 2>/dev/null

if [ "$1" == "--remove" ]; then
  rm -f "$AGENTS/$CALLS.plist" "$AGENTS/$ACC.plist"
  echo "Automation turned OFF."
  exit 0
fi

cat > "$AGENTS/$CALLS.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$CALLS</string>
  <key>ProgramArguments</key><array>
    <string>$PY</string><string>$FOLDER/tomorrow_calls.py</string>
    <string>--auto</string><string>--notify</string>
  </array>
  <key>WatchPaths</key><array><string>$HOME/Downloads</string></array>
  <key>ThrottleInterval</key><integer>30</integer>
  <key>WorkingDirectory</key><string>$FOLDER</string>
  <key>StandardOutPath</key><string>$FOLDER/automation_log.txt</string>
  <key>StandardErrorPath</key><string>$FOLDER/automation_log.txt</string>
</dict></plist>
EOF

cat > "$AGENTS/$ACC.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$ACC</string>
  <key>ProgramArguments</key><array>
    <string>$PY</string><string>$FOLDER/check_accuracy.py</string><string>--notify</string>
  </array>
  <key>StartCalendarInterval</key><dict>
    <key>Weekday</key><integer>1</integer>
    <key>Hour</key><integer>8</integer>
    <key>Minute</key><integer>0</integer>
  </dict>
  <key>WorkingDirectory</key><string>$FOLDER</string>
  <key>StandardOutPath</key><string>$FOLDER/automation_log.txt</string>
  <key>StandardErrorPath</key><string>$FOLDER/automation_log.txt</string>
</dict></plist>
EOF

launchctl bootstrap "gui/$(id -u)" "$AGENTS/$CALLS.plist"
launchctl bootstrap "gui/$(id -u)" "$AGENTS/$ACC.plist"

echo "Automation turned ON."
echo "  Python:  $PY"
echo "  Scripts: $FOLDER"
echo "  Log:     $FOLDER/automation_log.txt"
echo
echo "Next: export tomorrow's orders from RouteGenie. Within a minute you"
echo "should get the call list by iMessage. If not, open automation_log.txt."
