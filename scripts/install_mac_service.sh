#!/bin/bash
# Starts the worker at login on macOS. Remove with: launchctl bootout gui/$(id -u)/com.futureverse.worker
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; P="$HOME/Library/LaunchAgents/com.futureverse.worker.plist"
mkdir -p "$(dirname "$P")" "$ROOT/data/logs"
cat > "$P" <<X
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict><key>Label</key><string>com.futureverse.worker</string>
<key>ProgramArguments</key><array><string>/usr/bin/caffeinate</string><string>-i</string><string>$ROOT/.venv/bin/python</string><string>-m</string><string>futureverse</string><string>worker</string></array>
<key>WorkingDirectory</key><string>$ROOT</string><key>RunAtLoad</key><true/><key>KeepAlive</key><true/><key>ThrottleInterval</key><integer>60</integer>
<key>EnvironmentVariables</key><dict><key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string></dict>
<key>StandardErrorPath</key><string>$ROOT/data/logs/service.log</string></dict></plist>
X
launchctl bootout "gui/$(id -u)/com.futureverse.worker" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$P"
echo "Worker installed. It starts at login and restarts if it stops."
