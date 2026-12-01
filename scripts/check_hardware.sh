#!/usr/bin/env bash
# Bench and pre-gift health check. Runs the software diagnostics as the service user,
# then prints the manual checks that software cannot perform.
#
#   ./scripts/check_hardware.sh            # read-only checks (service may keep running)
#   ./scripts/check_hardware.sh --probe-nfc  # also talk to the PN532 (stops the service)
set -uo pipefail

VENV=/opt/record-console/venv
CFG=/etc/record-console/config.yaml
PROBE=0
[[ "${1:-}" == "--probe-nfc" ]] && PROBE=1

if [[ ! -x "$VENV/bin/record-console" ]]; then
  echo "record-console is not installed yet — run: sudo ./scripts/install_pi.sh" >&2
  exit 1
fi

RC=(sudo -u recordconsole "$VENV/bin/record-console" --config "$CFG")
STATUS=0
if [[ $PROBE -eq 1 ]]; then
  echo "Stopping the service so the reader can be probed…"
  sudo systemctl stop record-console.service
  "${RC[@]}" diagnostics --probe-nfc || STATUS=$?
  sudo systemctl start record-console.service
else
  "${RC[@]}" diagnostics || STATUS=$?
fi

cat <<'EOF'

  MANUAL CHECKS (software cannot see these)
  ─────────────────────────────────────────
  [ ] Power off. Multimeter across each speaker pair (L+/L−, R+/R−): ≈ 3–4 Ω, not 0 Ω.
  [ ] No continuity from ANY speaker terminal to GND — the amplifier is bridge-tied.
  [ ] Amplifier 5 V comes from its own fused branch, not a GPIO 5 V pin.
  [ ] 5 V rail under loud music ≥ 4.9 V at the Pi (watch `vcgencmd get_throttled`).
  [ ] PN532 interface switches/jumpers set to SPI for *your* module's legend.
  [ ] No metal behind the NFC window; puck magnet as small as practical.
  [ ] Record each result in docs/HARDWARE_TESTS.md with the date and observed values.
EOF
exit "$STATUS"
