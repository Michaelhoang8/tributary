#!/usr/bin/env bash
# Run HL7's official FHIR validator over every resource the engine produced. Used in CI.
set -euo pipefail
cd "$(dirname "$0")/.."
VERSION=7.0.10
SHA256=ffbde7e60e6a949a0bc6f73461732f06f47fad96e2df13bd95094c83e5143e37
V=build/validator
mkdir -p "$V"
JAR="$V/validator_cli.jar"
if [ ! -f "$JAR" ] || ! echo "$SHA256  $JAR" | sha256sum -c --status; then
  curl -sSL --retry 3 -o "$JAR" "https://github.com/hapifhir/org.hl7.fhir.core/releases/download/$VERSION/validator_cli.jar"
  echo "$SHA256  $JAR" | sha256sum -c --quiet
fi
python tools/hl7_validator.py prepare
rm -f "$V/outcome.json"

run() {
  # The validator exits non-zero when it finds errors; the summary step decides what that means.
  java -Xmx5g -jar "$JAR" "$V/in" -version 4.0.1 -ig "$V/ig" -allow-example-urls true -output "$V/outcome.json" "$@" > "$V/log.txt" 2>&1 || true
}
# First choice: check codes against HL7's terminology server (LOINC, SNOMED CT, UCUM, HL7 code systems).
timeout 30m bash -c "$(declare -f run); V=$V JAR=$JAR; run" || true
if [ -s "$V/outcome.json" ]; then
  echo "tx.fhir.org: LOINC, SNOMED CT, UCUM and HL7 code systems checked" > "$V/mode.txt"
else
  echo "terminology server unreachable; retrying with structure and profile checks only"
  tail -20 "$V/log.txt" || true
  run -tx n/a
  echo "no terminology server (structure, cardinality, data types and invariants only)" > "$V/mode.txt"
fi
[ -s "$V/outcome.json" ] || { echo "validator produced no output"; tail -40 "$V/log.txt"; exit 1; }
python tools/hl7_validator.py summarize
