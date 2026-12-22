#!/bin/sh
# Installs the Backroom agent as a systemd service.
#   curl -fsSL https://backroom.example.com/api/v1/agent/downloads/install-linux.sh | sudo sh -s -- --server https://backroom.example.com --token bke_...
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
[ -n "$SERVER" ] && [ -n "$TOKEN" ] || { echo "Usage: install-linux.sh --server URL --token TOKEN" >&2; exit 2; }
[ "$(id -u)" -eq 0 ] || { echo "Run this as root (sudo)." >&2; exit 1; }
SERVER="${SERVER%/}"
case "$SERVER" in
  https://*|http://localhost|http://localhost:*|http://127.0.0.1|http://127.0.0.1:*) ;;
  *) [ -n "$ALLOW_HTTP" ] || { echo "Use the https:// address. Over plain http, anyone on the network could swap the download. Add --allow-http only for a trial." >&2; exit 1; } ;;
esac
case "$(uname -m)" in
  x86_64|amd64) ARCH=amd64 ;;
  aarch64|arm64) ARCH=arm64 ;;
  *) echo "Unsupported CPU: $(uname -m)" >&2; exit 1 ;;
esac
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
curl -fsSL "$SERVER/api/v1/agent/downloads/backroom-agent-linux-$ARCH" -o "$TMP/backroom-agent"
curl -fsSL "$SERVER/api/v1/agent/downloads/backroom-agent-SHA256SUMS" -o "$TMP/SHA256SUMS"
curl -fsSL "$SERVER/api/v1/agent/downloads/backroom-agent.service" -o "$TMP/backroom-agent.service"
# Compare both downloads with the published checksums before installing anything.
check() {
  want=$(awk -v n="$1" '{ sub(/^\*/, "", $2) } $2 == n { print $1 }' "$TMP/SHA256SUMS")
  got=$(sha256sum "$2" | awk '{ print $1 }')
  [ -n "$want" ] && [ "$want" = "$got" ] || { echo "The checksum of $1 doesn't match. Nothing was installed." >&2; exit 1; }
}
check "backroom-agent-linux-$ARCH" "$TMP/backroom-agent"
check "backroom-agent.service" "$TMP/backroom-agent.service"
install -m 0755 "$TMP/backroom-agent" /usr/local/bin/backroom-agent
install -m 0644 "$TMP/backroom-agent.service" /etc/systemd/system/backroom-agent.service
/usr/local/bin/backroom-agent enrol --server "$SERVER" --token "$TOKEN"
systemctl daemon-reload
systemctl enable --now backroom-agent
echo "Backroom agent installed. It reports once a day. See what it sends with: backroom-agent show"
