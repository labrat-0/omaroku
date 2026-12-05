#!/usr/bin/env bash
# Rebuild shaders/aurora.frag.qsb from source and compare it with the committed copy.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
/usr/lib/qt6/bin/qsb --glsl "100es,120,150" --hlsl 50 --msl 12 -o "$tmp" shaders/aurora.frag
if cmp -s "$tmp" shaders/aurora.frag.qsb; then echo "shaders/aurora.frag.qsb matches its source ($(/usr/lib/qt6/bin/qsb --version))"
else echo "shaders/aurora.frag.qsb differs from a fresh build" >&2; exit 1; fi
