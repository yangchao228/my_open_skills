#!/usr/bin/env bash
set -euo pipefail

# Only a genuinely absent card is optional. Check both registry sources.
card="$1/skill-card.md"
expected="$(jq -rs '
  [.[0].card.sha256, (.[0].artifact.files[]?, .[1].version.files[]? |
    select(.path == "skill-card.md") | .sha256)] | map(select(. != null)) | unique |
  if length > 1 then error("conflicting Skill Card hashes") else .[0] // "" end
' "$2" "$3")"
if [ -z "$expected" ] && [ ! -e "$card" ] && [ ! -L "$card" ] &&
   ! jq -e '.card.available == true or any(.artifact.files[]?; .path=="skill-card.md")' "$2" >/dev/null &&
   ! jq -e 'any(.version.files[]?; .path=="skill-card.md")' "$3" >/dev/null; then
  echo "warning: optional Skill Card unavailable" >&2
  exit 0
fi
if [ ! -f "$card" ] || [ -L "$card" ] || ! [[ "$expected" =~ ^[a-f0-9]{64}$ ]]; then
  echo "error: missing Skill Card file or valid registry hash" >&2
  exit 1
fi
actual="$(shasum -a 256 "$card" | awk '{print $1}')"
[ "$actual" = "$expected" ] || { echo "error: Skill Card hash mismatch" >&2; exit 1; }
echo "$actual"
