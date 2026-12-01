#!/usr/bin/env bash
# Install or update the NFC Record Console on Raspberry Pi OS Lite (Bookworm or newer).
#
#   sudo ./scripts/install_pi.sh              # install/update and enable the service
#   sudo ./scripts/install_pi.sh --no-service # everything except enabling the service
#   sudo ./scripts/install_pi.sh --with-spotify
#
# Safe to re-run: it never overwrites /etc/record-console/config.yaml, the database,
# enrolled tags or your music. Audio is configured separately (setup_audio.sh).
set -euo pipefail

APP_USER=recordconsole
APP_DIR=/opt/record-console
VENV="$APP_DIR/venv"
ETC_DIR=/etc/record-console
STATE_DIR=/var/lib/record-console
SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENABLE_SERVICE=1
EXTRAS="hardware"

for arg in "$@"; do
  case "$arg" in
    --no-service) ENABLE_SERVICE=0 ;;
    --with-spotify) EXTRAS="hardware,spotify" ;;
    -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

say()  { printf '\n\033[1;33m▸ %s\033[0m\n' "$*"; }
ok()   { printf '  \033[32m✓\033[0m %s\n' "$*"; }
warn() { printf '  \033[33m!\033[0m %s\n' "$*"; }
die()  { printf '  \033[31m✗\033[0m %s\n' "$*" >&2; exit 1; }

[[ $EUID -eq 0 ]] || die "run with sudo"
[[ -f "$SRC_DIR/pyproject.toml" ]] || die "run from a checkout of the project"

# --------------------------------------------------------------------------- 1. platform
say "Checking the platform"
# shellcheck disable=SC1091
. /etc/os-release
ok "${PRETTY_NAME:-unknown OS}"
case "${VERSION_CODENAME:-}" in
  bookworm|trixie) ;;
  *) warn "tested on Raspberry Pi OS Bookworm/Trixie; ${VERSION_CODENAME:-this release} may need adjustments" ;;
esac
MODEL="$(tr -d '\0' </proc/device-tree/model 2>/dev/null || echo 'not a Raspberry Pi')"
ok "$MODEL"

# --------------------------------------------------------------------------- 2. packages
say "Installing system packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
PACKAGES=(python3-venv python3-pip python3-dev python3-lgpio mpv alsa-utils sqlite3 rsync)
# polkit provides the narrowly-scoped power-off permission (package name varies by release).
if apt-cache show polkitd >/dev/null 2>&1; then PACKAGES+=(polkitd); else PACKAGES+=(policykit-1); fi
apt-get install -y -qq --no-install-recommends "${PACKAGES[@]}"
ok "$(mpv --version | head -n1)"
ok "Python $(python3 -c 'import sys; print(sys.version.split()[0])')"
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' || die "Python 3.11+ required"

# --------------------------------------------------------------------------- 3. SPI
say "Enabling SPI for the PN532"
if command -v raspi-config >/dev/null; then
  raspi-config nonint do_spi 0
  ok "SPI enabled (takes effect after a reboot if it was off)"
else
  warn "raspi-config not found; enable SPI manually (dtparam=spi=on)"
fi

# --------------------------------------------------------------------------- 4. account
say "Creating the service account"
if ! id -u "$APP_USER" >/dev/null 2>&1; then
  useradd --system --user-group --home-dir "$STATE_DIR" --shell /usr/sbin/nologin "$APP_USER"
  ok "created $APP_USER"
else
  ok "$APP_USER exists"
fi
for group in gpio spi audio; do
  if getent group "$group" >/dev/null; then usermod -aG "$group" "$APP_USER"; fi
done
ok "groups: $(id -nG "$APP_USER")"
# Let the admin who ran sudo copy music in without root.
if [[ -n "${SUDO_USER:-}" && "$SUDO_USER" != root ]]; then
  usermod -aG "$APP_USER" "$SUDO_USER"
  ok "$SUDO_USER may add music (log out and back in once)"
fi

# --------------------------------------------------------------------------- 5. code
say "Installing the application into $VENV"
install -d -m 0755 "$APP_DIR"
if [[ ! -x "$VENV/bin/python" ]]; then
  # System site packages give us Raspberry Pi OS's lgpio build for gpiozero.
  python3 -m venv --system-site-packages "$VENV"
fi
"$VENV/bin/pip" install --quiet --upgrade pip
"$VENV/bin/pip" install --quiet "${SRC_DIR}[${EXTRAS}]"
install -m 0644 "$SRC_DIR/records.csv" "$APP_DIR/records.csv"
install -m 0644 "$SRC_DIR/README.md" "$APP_DIR/README.md"
# `record-console …` for the owner: runs as the service account with the system config.
install -m 0755 "$SRC_DIR/deployment/record-console-cli" /usr/local/bin/record-console
ok "record-console $("$VENV/bin/record-console" version | awk '{print $2}')"
"$VENV/bin/python" - <<'PY' || warn "hardware libraries could not be imported (expected off-Pi)"
import importlib.metadata as md
for name in ("adafruit-circuitpython-pn532", "adafruit-blinka", "gpiozero"):
    print(f"  ✓ {name} {md.version(name)}")
import adafruit_pn532.spi, gpiozero  # noqa: F401  (verifies the APIs we rely on import)
PY

# --------------------------------------------------------------------------- 6. config & data
say "Configuration and data"
install -d -m 0755 "$ETC_DIR"
if [[ ! -f "$ETC_DIR/config.yaml" ]]; then
  install -m 0644 "$SRC_DIR/config.example.yaml" "$ETC_DIR/config.yaml"
  ok "wrote $ETC_DIR/config.yaml (edit to taste)"
else
  ok "kept your existing $ETC_DIR/config.yaml"
fi
install -d -o "$APP_USER" -g "$APP_USER" -m 0750 "$STATE_DIR"
install -d -o "$APP_USER" -g "$APP_USER" -m 2775 "$STATE_DIR/music"
RC=(sudo -u "$APP_USER" "$VENV/bin/record-console" --config "$ETC_DIR/config.yaml")
"${RC[@]}" init-db
"${RC[@]}" seed --csv "$APP_DIR/records.csv"

# --------------------------------------------------------------------------- 7. permissions
say "Power-off permission (polkit)"
if [[ -d /etc/polkit-1/rules.d ]]; then
  install -m 0644 "$SRC_DIR/deployment/50-record-console.rules" /etc/polkit-1/rules.d/
  ok "installed /etc/polkit-1/rules.d/50-record-console.rules"
else
  warn "polkit rules directory missing; long-press shutdown will be refused"
fi

# --------------------------------------------------------------------------- 8. service
say "systemd service"
install -m 0644 "$SRC_DIR/deployment/record-console.service" /etc/systemd/system/
systemctl daemon-reload
if [[ $ENABLE_SERVICE -eq 1 ]]; then
  systemctl enable record-console.service >/dev/null
  systemctl restart record-console.service
  ok "record-console.service enabled and (re)started"
else
  ok "installed (not enabled: --no-service)"
fi

cat <<EOF

  Next steps
  ──────────
  1. Audio:      sudo $SRC_DIR/scripts/setup_audio.sh   (reboot, then run it again)
  2. Check:      $SRC_DIR/scripts/check_hardware.sh
  3. Music:      copy files into $STATE_DIR/music, then
                 record-console set-media mj-beat-it --file "Michael Jackson/Beat It.flac"
  4. Tags:       sudo systemctl stop record-console
                 record-console enroll --all
                 sudo systemctl start record-console
EOF
