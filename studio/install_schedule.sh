#!/bin/bash
# Usage: install_schedule.sh [install|uninstall]. macOS launchd, 08:00 morning and 19:00 evening (local time).
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
AGENTS="$HOME/Library/LaunchAgents"
PY="$DIR/../.venv-studio/bin/python"
LABELS="com.futureverse.studio.morning:8:morning com.futureverse.studio.evening:19:evening"
if [ "${1:-install}" = "uninstall" ]; then
  for e in $LABELS; do l=${e%%:*}
    launchctl bootout "gui/$(id -u)/$l" 2>/dev/null || true
    rm -f "${AGENTS:?}/${l:?}.plist"
  done
  echo "uninstalled"; exit 0
fi
mkdir -p "$AGENTS" "$DIR/work"
for e in $LABELS; do l=${e%%:*}; r=${e#*:}; h=${r%%:*}; s=${r#*:}
cat > "$AGENTS/$l.plist" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>$l</string>
<key>ProgramArguments</key><array><string>$PY</string><string>$DIR/daily.py</string><string>$s</string></array>
<key>StartCalendarInterval</key><dict><key>Hour</key><integer>$h</integer><key>Minute</key><integer>0</integer></dict>
<key>StandardOutPath</key><string>$DIR/work/$s.log</string>
<key>StandardErrorPath</key><string>$DIR/work/$s.log</string>
<key>Nice</key><integer>10</integer>
</dict></plist>
PL
launchctl bootout "gui/$(id -u)/$l" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$AGENTS/$l.plist"
done
echo "installed: 08:00 morning, 19:00 evening"
