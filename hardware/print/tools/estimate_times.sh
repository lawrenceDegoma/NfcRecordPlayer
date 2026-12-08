#!/usr/bin/env bash
# Rough print-time estimates with the PrusaSlicer CLI and an Ultimaker-like
# profile (tools/ultimaker_like.ini). These are ESTIMATES: the library's
# Ultimaker Cura estimate is the one that counts.
#   brew install --cask prusaslicer   (once)
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
PS="${PRUSASLICER:-/Applications/PrusaSlicer.app/Contents/MacOS/PrusaSlicer}"
out="$(mktemp -d)"
for f in "$here"/stl/plates/*.stl "$here"/stl/parts/*.stl; do
  n="$(basename "$f" .stl)"
  "$PS" --export-gcode --load "$here/tools/ultimaker_like.ini" --dont-arrange --center 107,95 \
        -o "$out/$n.gcode" "$f" >/dev/null 2>&1 || { echo "$n | slice failed"; continue; }
  t="$(grep -m1 'estimated printing time (normal mode)' "$out/$n.gcode" | cut -d= -f2)"
  g="$(grep -m1 'filament used \[g\]' "$out/$n.gcode" | cut -d= -f2)"
  printf '%-34s %12s %8s g\n' "$n" "$t" "$g"
done
rm -rf "$out"
