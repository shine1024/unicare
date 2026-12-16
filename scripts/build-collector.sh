#!/bin/sh
# Build the collector for Windows and Linux into dist/collector (kept out of Git).
# Needs only Docker: Go runs inside the golang image, so this PC needs no Go install.
set -eu
cd "$(dirname "$0")/.."
OUT=dist/collector
mkdir -p "$OUT/windows" "$OUT/linux"
docker run --rm -v "$PWD/collectors":/src -v "$PWD/$OUT":/out -w /src \
    -e GOFLAGS=-buildvcs=false -e CGO_ENABLED=0 golang:1.26-alpine sh -c '
    go test ./... >/dev/null
    GOOS=windows GOARCH=amd64 go build -trimpath -ldflags="-s -w" -o /out/windows/collector.exe ./cmd/collector
    GOOS=linux GOARCH=amd64 go build -trimpath -ldflags="-s -w" -o /out/linux/collector ./cmd/collector'
cp examples/collector.conf "$OUT/linux/collector.conf"
cp examples/collector-windows.conf "$OUT/windows/collector.conf"
cp collectors/README.md "$OUT/README.md"
echo "만들었습니다: $OUT"
ls -lh "$OUT/windows" "$OUT/linux" | awk 'NF > 5 {print "  " $NF " " $5}'
