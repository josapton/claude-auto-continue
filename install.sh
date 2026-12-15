#!/usr/bin/env sh
set -eu

PROJECT_ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
AUTOSTART=${1:-}

case "$(uname -s)" in
    Linux)
        if ! python3 -c 'import pyatspi' >/dev/null 2>&1; then
            echo "pyatspi is missing. Install python3-pyatspi and gir1.2-atspi-2.0." >&2
            exit 1
        fi
        ;;
    Darwin)
        if ! command -v osascript >/dev/null 2>&1; then
            echo "osascript is unavailable; this installer requires macOS." >&2
            exit 1
        fi
        ;;
    *)
        echo "Unsupported operating system." >&2
        exit 1
        ;;
esac

if [ "$AUTOSTART" = "--autostart" ]; then
    if [ "$(uname -s)" = "Linux" ]; then
        SERVICE_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
        SERVICE_FILE="$SERVICE_DIR/claude-auto-continue.service"
        mkdir -p "$SERVICE_DIR"
        cat > "$SERVICE_FILE" <<EOF
[Unit]
Description=Claude Auto Continue

[Service]
Type=simple
ExecStart=/usr/bin/python3 "$PROJECT_ROOT/auto_continue.py"
Restart=on-failure

[Install]
WantedBy=default.target
EOF
        systemctl --user daemon-reload
        systemctl --user enable --now claude-auto-continue.service
        echo "Linux user service installed."
    else
        AGENT_DIR="$HOME/Library/LaunchAgents"
        PLIST="$AGENT_DIR/com.jokosaptono.claude-auto-continue.plist"
        mkdir -p "$AGENT_DIR"
        cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.jokosaptono.claude-auto-continue</string>
  <key>ProgramArguments</key>
  <array>
    <string>/usr/bin/python3</string>
    <string>$PROJECT_ROOT/auto_continue.py</string>
  </array>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
</dict>
</plist>
EOF
        launchctl bootstrap "gui/$(id -u)" "$PLIST"
        echo "macOS Launch Agent installed."
    fi
else
    echo "Claude Auto Continue is ready at '$PROJECT_ROOT/auto_continue.py'."
fi
