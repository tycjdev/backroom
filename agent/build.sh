#!/bin/sh
# Builds the agent for every supported platform into ./dist, plus the install scripts.
set -eu
cd "$(dirname "$0")"
VERSION="${VERSION:-1.0.0}"
OUT="${OUT:-dist}"
rm -rf "$OUT" && mkdir -p "$OUT"
for target in linux/amd64 linux/arm64 windows/amd64 darwin/amd64 darwin/arm64; do
  os="${target%/*}"; arch="${target#*/}"
  ext=""; [ "$os" = windows ] && ext=".exe"
  CGO_ENABLED=0 GOOS="$os" GOARCH="$arch" go build -trimpath -ldflags "-s -w -X main.Version=$VERSION" \
    -o "$OUT/backroom-agent-$os-$arch$ext" .
done
cp install/* "$OUT/"
sums=$(cd "$OUT" && sha256sum backroom-agent* com.backroom.agent.plist)
printf '%s\n' "$sums" > "$OUT/backroom-agent-SHA256SUMS"
ls -la "$OUT"
