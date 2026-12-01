#!/usr/bin/env bash
# Try the console on a laptop — no Raspberry Pi, reader or speakers required.
#
#   ./scripts/run_simulation.sh          # narrated ~30 s demo of every behaviour
#   ./scripts/run_simulation.sh -i       # interactive: place records, turn the knob…
#   ./scripts/run_simulation.sh --test   # run the automated test suite
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

if [[ ! -x .venv/bin/record-console ]]; then
  echo "Setting up a local virtualenv (.venv)…"
  if command -v uv >/dev/null; then
    uv venv --quiet --python 3.11 .venv
    uv pip install --quiet --python .venv -e '.[dev]'
  else
    python3 -m venv .venv
    .venv/bin/pip install --quiet --upgrade pip
    .venv/bin/pip install --quiet -e '.[dev]'
  fi
fi

case "${1:-}" in
  -i|--interactive) exec .venv/bin/record-console run --simulate --csv records.csv ;;
  --test) exec .venv/bin/python -m pytest -q ;;
  *) exec .venv/bin/record-console run --simulate --demo --csv records.csv ;;
esac
