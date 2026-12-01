# NFC Record Console

The full product and engineering spec is in docs/CLAUDE.md (imported below). Hardware
reference: docs/HARDWARE_DESIGN.md. Behaviour tables and test traceability:
docs/STATE_MACHINE.md.

@docs/CLAUDE.md

## Working on this repo

- Python 3.11+ (matches Raspberry Pi OS Bookworm). Dev env: `uv venv --python 3.11 .venv && uv pip install --python .venv -e '.[dev]'`
- Tests: `.venv/bin/python -m pytest -q` (simulated time; the mpv integration test runs only if `mpv` is installed)
- Lint/format: `uvx ruff check src tests && uvx ruff format --check src tests`; shell: `uvx --from shellcheck-py shellcheck scripts/*.sh`
- Simulator: `./scripts/run_simulation.sh` (demo) or `-i` (interactive)
- Keep `detector.py` and `state_machine.py` pure (no I/O, no wall clock). Side effects belong in `engine.py`.
- Test fixtures use synthetic tag UIDs that start with `F0`. Never put real UIDs, Spotify IDs or audio in the repo.
