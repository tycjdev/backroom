#!/bin/sh
# Installs the Backroom agent on macOS as a launch daemon.
#   curl -fsSL https://backroom.example.com/api/v1/agent/downloads/install-macos.sh | sudo sh -s -- --server https://backroom.example.com --token bke_...
set -eu
SERVER=""; TOKEN=""; ALLOW_HTTP=""
while [ $# -gt 0 ]; do
  case "$1" in
    --server) SERVER="$2"; shift 2 ;;
    --token) TOKEN="$2"; shift 2 ;;
    --allow-http) ALLOW_HTTP=1; shift ;;  # only for a trial on a network you trust
    *) echo "Unknown option $1" >&2; exit 2 ;;
  esac
done
[ -n "$SERVER" ] && [ -n "$TOKEN" ] || { echo "Usage: install-macos.sh --server URL --token TOKEN" >&2; exit 2; }
[ "$(id -u)" -eq 0 ] || { echo "Run this with sudo." >&2; exit 1; }
SERVER="${SERVER%/}"
case "$SERVER" in
  https://*|http://localhost|http://localhost:*|http://127.0.0.1|http://127.0.0.1:*) ;;
  *) [ -n "$ALLOW_HTTP" ] || { echo "Use the https:// address. Over plain http, anyone on the network could swap the download. Add --allow-http only for a trial." >&2; exit 1; } ;;
esac
case "$(uname -m)" in arm64) ARCH=arm64 ;; *) ARCH=amd64 ;; esac
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
curl -fsSL "$SERVER/api/v1/agent/downloads/backroom-agent-darwin-$ARCH" -o "$TMP/backroom-agent"
curl -fsSL "$SERVER/api/v1/agent/downloads/backroom-agent-SHA256SUMS" -o "$TMP/SHA256SUMS"
curl -fsSL "$SERVER/api/v1/agent/downloads/com.backroom.agent.plist" -o "$TMP/com.backroom.agent.plist"
# Compare both downloads with the published checksums before installing anything.
check() {
  want=$(awk -v n="$1" '{ sub(/^\*/, "", $2) } $2 == n { print $1 }' "$TMP/SHA256SUMS")
  got=$(shasum -a 256 "$2" | awk '{ print $1 }')
  [ -n "$want" ] && [ "$want" = "$got" ] || { echo "The checksum of $1 doesn't match. Nothing was installed." >&2; exit 1; }
}
check "backroom-agent-darwin-$ARCH" "$TMP/backroom-agent"
check "com.backroom.agent.plist" "$TMP/com.backroom.agent.plist"
mkdir -p /usr/local/bin
install -m 0755 "$TMP/backroom-agent" /usr/local/bin/backroom-agent
# Downloaded builds aren't notarised yet, so clear the quarantine flag on our own binary only.
xattr -d com.apple.quarantine /usr/local/bin/backroom-agent 2>/dev/null || true
install -m 0644 "$TMP/com.backroom.agent.plist" /Library/LaunchDaemons/com.backroom.agent.plist
/usr/local/bin/backroom-agent enrol --server "$SERVER" --token "$TOKEN"
launchctl bootout system/com.backroom.agent 2>/dev/null || true
launchctl bootstrap system /Library/LaunchDaemons/com.backroom.agent.plist
echo "Backroom agent installed. It reports once a day. See what it sends with: backroom-agent show"
