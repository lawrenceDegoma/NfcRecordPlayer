#!/usr/bin/env bash
# Configure stereo I²S audio for the Adafruit dual MAX98357A amplifier (product 6513).
#
#   sudo ./scripts/setup_audio.sh                       # phase 1: overlay → reboot
#   sudo ./scripts/setup_audio.sh                       # phase 2: ALSA device + test
#   sudo ./scripts/setup_audio.sh --overlay max98357a   # alternative overlay
#   sudo ./scripts/setup_audio.sh --no-anti-pop         # skip the keep-alive stream
#
# It inspects before it changes anything: OS release, where config.txt lives, which
# overlays this kernel actually ships, and the ALSA cards present after reboot.
# Every edit is idempotent (a marked block) and backed up first.
set -euo pipefail

OVERLAY="hifiberry-dac"   # generic I²S DAC overlay: BCLK GPIO18, LRCLK GPIO19, DIN GPIO21
ANTI_POP=1
RATE=44100
SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BEGIN="# >>> record-console audio (managed by setup_audio.sh) >>>"
END="# <<< record-console audio <<<"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --overlay) OVERLAY="$2"; shift 2 ;;
    --no-anti-pop) ANTI_POP=0; shift ;;
    -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

say()  { printf '\n\033[1;33m▸ %s\033[0m\n' "$*"; }
ok()   { printf '  \033[32m✓\033[0m %s\n' "$*"; }
warn() { printf '  \033[33m!\033[0m %s\n' "$*"; }
die()  { printf '  \033[31m✗\033[0m %s\n' "$*" >&2; exit 1; }

[[ $EUID -eq 0 ]] || die "run with sudo"

say "Inspecting this system"
# shellcheck disable=SC1091
. /etc/os-release
ok "${PRETTY_NAME:-unknown OS}, kernel $(uname -r)"
if [[ -f /boot/firmware/config.txt ]]; then
  CONFIG_TXT=/boot/firmware/config.txt; OVERLAY_DIR=/boot/firmware/overlays
elif [[ -f /boot/config.txt ]]; then
  CONFIG_TXT=/boot/config.txt; OVERLAY_DIR=/boot/overlays
else
  die "cannot find config.txt"
fi
ok "boot config: $CONFIG_TXT"
[[ -f "$OVERLAY_DIR/$OVERLAY.dtbo" ]] || die "overlay $OVERLAY.dtbo not shipped by this kernel (see $OVERLAY_DIR)"
ok "overlay available: $OVERLAY"

# --------------------------------------------------------------------------- phase 1
say "Device-tree overlay"
BLOCK="$BEGIN
# I²S stereo amplifier: BCLK GPIO18, LRCLK GPIO19, DIN GPIO21. Onboard audio off so
# the amplifier is the only (and default) sound card.
dtparam=audio=off
dtoverlay=$OVERLAY
$END"
CURRENT="$(sed -n "/^$BEGIN\$/,/^$END\$/p" "$CONFIG_TXT")"
if [[ "$CURRENT" == "$BLOCK" ]]; then
  ok "config.txt already configured"
else
  cp -p "$CONFIG_TXT" "$CONFIG_TXT.record-console.$(date +%Y%m%d-%H%M%S).bak"
  sed -i "/^$BEGIN\$/,/^$END\$/d" "$CONFIG_TXT"
  printf '\n%s\n' "$BLOCK" >>"$CONFIG_TXT"
  ok "config.txt updated (backup saved next to it)"
  if grep -qE '^\s*dtoverlay=(hifiberry-dac|max98357a|i2s-mmap)' <(sed "/^$BEGIN\$/,/^$END\$/d" "$CONFIG_TXT"); then
    warn "another I²S overlay line exists outside the managed block — remove it to avoid conflicts"
  fi
fi

say "Looking for the I²S sound card"
CARD="$(aplay -l 2>/dev/null | sed -nE 's/^card [0-9]+: ([^ ]+) \[([^]]*)\].*/\1/p' | grep -iE 'hifiberry|max98357|i2s|dac' | head -n1 || true)"
if [[ -z "$CARD" ]]; then
  echo
  aplay -l 2>/dev/null || true
  warn "no I²S card yet — reboot (sudo reboot) and run this script again"
  exit 0
fi
ok "found ALSA card: $CARD"

# --------------------------------------------------------------------------- phase 2
say "Shared ALSA device 'recordconsole'"
ASOUND=/etc/asound.conf
if [[ -f "$ASOUND" ]] && ! grep -q "record-console" "$ASOUND"; then
  cp -p "$ASOUND" "$ASOUND.record-console.$(date +%Y%m%d-%H%M%S).bak"
  warn "existing $ASOUND backed up and replaced"
fi
cat >"$ASOUND" <<EOF
# Managed by record-console scripts/setup_audio.sh — re-run the script to regenerate.
# dmix lets mpv and the anti-pop keep-alive share the amplifier; plug converts formats.
pcm.recordconsole {
  type plug
  slave.pcm "recordconsole_dmix"
}
pcm.recordconsole_dmix {
  type dmix
  ipc_key 52173
  ipc_perm 0666
  slave {
    pcm "hw:CARD=$CARD,DEV=0"
    rate $RATE
    channels 2
    format S16_LE
    period_size 1024
    buffer_size 8192
  }
}
ctl.recordconsole {
  type hw
  card "$CARD"
}
pcm.!default recordconsole
ctl.!default recordconsole
EOF
ok "wrote $ASOUND for card $CARD"

if [[ $ANTI_POP -eq 1 ]]; then
  install -m 0644 "$SRC_DIR/deployment/record-console-audio-keepalive.service" /etc/systemd/system/
  systemctl daemon-reload
  systemctl enable --now record-console-audio-keepalive.service >/dev/null
  ok "anti-pop keep-alive running"
else
  systemctl disable --now record-console-audio-keepalive.service >/dev/null 2>&1 || true
  ok "anti-pop keep-alive disabled"
fi

CFG=/etc/record-console/config.yaml
if [[ -f "$CFG" ]] && grep -qE '^\s*audio_device:\s*auto\s*(#.*)?$' "$CFG"; then
  sed -i -E 's|^(\s*)audio_device:\s*auto|\1audio_device: alsa/recordconsole|' "$CFG"
  ok "set playback.local.audio_device: alsa/recordconsole in $CFG"
  systemctl try-restart record-console.service || true
else
  warn "make sure $CFG has  playback.local.audio_device: alsa/recordconsole"
fi

say "Speaker test"
echo "  Stopping the console briefly so the test has the speakers to itself…"
systemctl stop record-console.service 2>/dev/null || true
sudo -u recordconsole /opt/record-console/venv/bin/record-console --config "$CFG" speaker-test || warn "speaker test failed"
systemctl start record-console.service 2>/dev/null || true
cat <<'EOF'

  Listen for: a soft chime on the LEFT speaker only, then on the RIGHT only.
  Swapped? Swap the L and R speaker leads at the amplifier terminals.
  Never connect a speaker − terminal to ground: the outputs are bridge-tied.
EOF
