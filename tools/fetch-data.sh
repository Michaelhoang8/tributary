#!/usr/bin/env bash
# Fetch Synthea's published FHIR R4 sample data at a pinned commit and check it.
set -euo pipefail
REPO=https://github.com/synthetichealth/synthea-sample-data.git
COMMIT=88f0535658d12b64c49ae52c9831b1104c0f48bd   # 25 Nov 2026
FILE=downloads/latest/synthea_sample_data_fhir_latest.zip
SHA256=171d47ce7583069da5b86d2b9c9511d02c6c2dd8d368c8caddf91e7c82779c89
OUT="$(cd "$(dirname "$0")/.." && pwd)/data/synthea_sample_data_fhir_latest.zip"

if [ -f "$OUT" ] && echo "$SHA256  $OUT" | sha256sum -c --status; then echo "data already present"; exit 0; fi
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
git -C "$tmp" init -q
git -C "$tmp" remote add origin "$REPO"
git -C "$tmp" fetch -q --depth 1 --filter=blob:none origin "$COMMIT"
git -C "$tmp" show "$COMMIT:$FILE" > "$tmp/data.zip"
echo "$SHA256  $tmp/data.zip" | sha256sum -c --quiet
mkdir -p "$(dirname "$OUT")"
mv "$tmp/data.zip" "$OUT"
echo "fetched $(du -h "$OUT" | cut -f1) to data/"
