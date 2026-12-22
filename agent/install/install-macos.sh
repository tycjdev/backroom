#!/bin/sh
# Installs the Backroom agent on macOS as a launch daemon.
#   curl -fsSL https://backroom.example.com/api/v1/agent/downloads/install-macos.sh | sudo sh -s -- --server https://backroom.example.com --token bke_...
set -eu
SERVER=""; TOKEN=""
while [ $# -gt 0 ]; do
  case "$1" in
    --server) SERVER="$2"; shift 2 ;;
    --token) TOKEN="$2"; shift 2 ;;
    *) echo "Unknown option $1" >&2; exit 2 ;;
  esac
done
[ -n "$SERVER" ] && [ -n "$TOKEN" ] || { echo "Usage: install-macos.sh --server URL --token TOKEN" >&2; exit 2; }
[ "$(id -u)" -eq 0 ] || { echo "Run this with sudo." >&2; exit 1; }
case "$(uname -m)" in arm64) ARCH=arm64 ;; *) ARCH=amd64 ;; esac
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
curl -fsSL "$SERVER/api/v1/agent/downloads/backroom-agent-darwin-$ARCH" -o "$TMP/backroom-agent"
curl -fsSL "$SERVER/api/v1/agent/downloads/com.backroom.agent.plist" -o "$TMP/com.backroom.agent.plist"
mkdir -p /usr/local/bin
install -m 0755 "$TMP/backroom-agent" /usr/local/bin/backroom-agent
# Downloaded builds aren't notarised yet, so clear the quarantine flag on our own binary only.
xattr -d com.apple.quarantine /usr/local/bin/backroom-agent 2>/dev/null || true
install -m 0644 "$TMP/com.backroom.agent.plist" /Library/LaunchDaemons/com.backroom.agent.plist
/usr/local/bin/backroom-agent enrol --server "$SERVER" --token "$TOKEN"
launchctl bootout system/com.backroom.agent 2>/dev/null || true
launchctl bootstrap system /Library/LaunchDaemons/com.backroom.agent.plist
echo "Backroom agent installed. It reports once a day. See what it sends with: backroom-agent show"
