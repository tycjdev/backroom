#!/bin/sh
# Installs the Backroom agent as a systemd service.
#   curl -fsSL https://backroom.example.com/api/v1/agent/downloads/install-linux.sh | sudo sh -s -- --server https://backroom.example.com --token bke_...
set -eu
SERVER=""; TOKEN=""
while [ $# -gt 0 ]; do
  case "$1" in
    --server) SERVER="$2"; shift 2 ;;
    --token) TOKEN="$2"; shift 2 ;;
    *) echo "Unknown option $1" >&2; exit 2 ;;
  esac
done
[ -n "$SERVER" ] && [ -n "$TOKEN" ] || { echo "Usage: install-linux.sh --server URL --token TOKEN" >&2; exit 2; }
[ "$(id -u)" -eq 0 ] || { echo "Run this as root (sudo)." >&2; exit 1; }
case "$(uname -m)" in
  x86_64|amd64) ARCH=amd64 ;;
  aarch64|arm64) ARCH=arm64 ;;
  *) echo "Unsupported CPU: $(uname -m)" >&2; exit 1 ;;
esac
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
curl -fsSL "$SERVER/api/v1/agent/downloads/backroom-agent-linux-$ARCH" -o "$TMP/backroom-agent"
curl -fsSL "$SERVER/api/v1/agent/downloads/backroom-agent.service" -o "$TMP/backroom-agent.service"
install -m 0755 "$TMP/backroom-agent" /usr/local/bin/backroom-agent
install -m 0644 "$TMP/backroom-agent.service" /etc/systemd/system/backroom-agent.service
/usr/local/bin/backroom-agent enrol --server "$SERVER" --token "$TOKEN"
systemctl daemon-reload
systemctl enable --now backroom-agent
echo "Backroom agent installed. It reports once a day. See what it sends with: backroom-agent show"
