"""Health checks for the bench and for the owner: ``record-console diagnostics``.

Every check is read-only and safe to run while the service is active (the NFC probe is
opt-in and refuses to run if the service owns the reader). Software cannot detect a
shorted speaker lead — that stays a manual multimeter check (docs/HARDWARE_TESTS.md).
"""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from .config import Config
from .models import Backend


class Status(StrEnum):
    OK = "ok"
    WARN = "warn"
    FAIL = "fail"
    INFO = "info"
    SKIP = "skip"


@dataclass(frozen=True, slots=True)
class Check:
    name: str
    status: Status
    detail: str


THROTTLE_BITS = {
    0: "under-voltage now",
    1: "ARM frequency capped now",
    2: "throttled now",
    3: "soft temperature limit now",
    16: "under-voltage has occurred since boot",
    17: "frequency capping has occurred",
    18: "throttling has occurred",
    19: "soft temperature limit has occurred",
}


def _run(argv: list[str], timeout: float = 5.0) -> tuple[int, str]:
    if shutil.which(argv[0]) is None:
        return 127, ""
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=False)  # noqa: S603
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def _read(path: str) -> str | None:
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace").strip("\x00\n ")
    except OSError:
        return None


def is_raspberry_pi() -> bool:
    model = _read("/proc/device-tree/model") or ""
    return "Raspberry Pi" in model


def service_active(name: str = "record-console") -> bool:
    code, _ = _run(["systemctl", "is-active", "--quiet", name])
    return code == 0


def parse_throttled(value: int) -> list[str]:
    return [label for bit, label in THROTTLE_BITS.items() if value & (1 << bit)]


# --------------------------------------------------------------------------- checks


def check_system() -> Check:
    model = _read("/proc/device-tree/model")
    os_release = _read("/etc/os-release") or ""
    pretty = re.search(r'^PRETTY_NAME="?([^"\n]+)', os_release, re.M)
    os_name = pretty.group(1) if pretty else platform.platform(terse=True)
    if model and "Raspberry Pi" in model:
        return Check("System", Status.OK, f"{model} · {os_name}")
    return Check("System", Status.INFO, f"not a Raspberry Pi ({os_name}) — hardware checks skipped")


def check_power() -> Check:
    code, out = _run(["vcgencmd", "get_throttled"])
    if code == 127:
        return Check("Power", Status.SKIP, "vcgencmd not available")
    match = re.search(r"throttled=(0x[0-9a-fA-F]+)", out)
    if code != 0 or not match:
        return Check("Power", Status.WARN, f"could not read throttling state ({out[:60]})")
    value = int(match.group(1), 16)
    problems = parse_throttled(value)
    if not problems:
        return Check("Power", Status.OK, f"no under-voltage or throttling (throttled={match.group(1)})")
    now = value & 0xF
    return Check("Power", Status.FAIL if now else Status.WARN, "; ".join(problems))


def check_thermal() -> Check:
    raw = _read("/sys/class/thermal/thermal_zone0/temp")
    if raw is None or not raw.isdigit():
        return Check("Thermal", Status.SKIP, "no thermal sensor")
    celsius = int(raw) / 1000
    if celsius >= 80:
        return Check("Thermal", Status.FAIL, f"{celsius:.1f} °C — too hot, check ventilation")
    if celsius >= 70:
        return Check("Thermal", Status.WARN, f"{celsius:.1f} °C — warm")
    return Check("Thermal", Status.OK, f"{celsius:.1f} °C")


def check_spi() -> Check:
    if not is_raspberry_pi():
        return Check("SPI", Status.SKIP, "not a Raspberry Pi")
    devices = sorted(str(p) for p in Path("/dev").glob("spidev0.*"))
    if not devices:
        return Check("SPI", Status.FAIL, "no /dev/spidev0.* — enable SPI (sudo raspi-config nonint do_spi 0)")
    if not os.access(devices[0], os.R_OK | os.W_OK):
        return Check("SPI", Status.WARN, f"{devices[0]} exists but this user can't open it (add to group 'spi')")
    return Check("SPI", Status.OK, ", ".join(devices))


def check_gpio() -> Check:
    if not is_raspberry_pi():
        return Check("GPIO", Status.SKIP, "not a Raspberry Pi")
    chips = sorted(Path("/dev").glob("gpiochip*"))
    if not chips:
        return Check("GPIO", Status.FAIL, "no /dev/gpiochip* devices")
    if not os.access(chips[0], os.R_OK | os.W_OK):
        return Check("GPIO", Status.WARN, f"{chips[0]} not accessible (add this user to group 'gpio')")
    return Check("GPIO", Status.OK, f"{len(chips)} GPIO chip(s) accessible")


def check_audio(config: Config) -> list[Check]:
    checks = []
    code, out = _run([config.playback.local.mpv_path, "--version"])
    if code == 127:
        checks.append(Check("Player", Status.FAIL, "mpv not installed (sudo apt install mpv)"))
    else:
        first = out.splitlines()[0] if out else "mpv"
        checks.append(Check("Player", Status.OK, first[:70]))
    code, out = _run(["aplay", "-l"])
    if code == 127:
        checks.append(Check("Audio out", Status.SKIP, "aplay not available"))
    else:
        cards = re.findall(r"^card \d+: (\S+) \[([^\]]+)\]", out, re.M)
        i2s = [c for c in cards if re.search(r"hifiberry|max98357|i2s|dac", " ".join(c), re.I)]
        if i2s:
            checks.append(Check("Audio out", Status.OK, f"I²S card {i2s[0][0]} [{i2s[0][1]}]"))
        elif cards:
            names = ", ".join(c[0] for c in cards)
            checks.append(
                Check("Audio out", Status.WARN, f"no I²S card found (have: {names}) — run scripts/setup_audio.sh")
            )
        else:
            checks.append(Check("Audio out", Status.FAIL, "no ALSA playback devices"))
    device = config.playback.local.audio_device
    checks.append(Check("Audio device", Status.INFO, f"mpv --audio-device={device}"))
    return checks


def check_database(config: Config) -> list[Check]:
    from .db import Repository, RepositoryError, schema_version

    path = config.paths.database
    if not path.exists():
        return [Check("Database", Status.FAIL, f"{path} missing — run `record-console init-db` and `seed`")]
    try:
        repo = Repository.open(path, create=False)
    except (RepositoryError, OSError, Exception) as exc:  # sqlite3.Error included
        return [Check("Database", Status.FAIL, f"cannot open {path}: {exc}")]
    try:
        records = repo.list_records()
        version = schema_version(repo.conn)
    finally:
        repo.close()
    tagged = sum(1 for r in records if r.tag_uid)
    configured = sum(1 for r in records if r.media_ref() is not None)
    checks = [Check("Database", Status.OK, f"schema v{version} · {len(records)} records")]
    status = Status.OK if records and tagged == len(records) else Status.WARN
    checks.append(Check("Tags", status, f"{tagged}/{len(records)} records have an NFC tag enrolled"))
    status = Status.OK if records and configured == len(records) else Status.WARN
    checks.append(Check("Media", status, f"{configured}/{len(records)} records have music configured"))
    missing = media_problems(config, records)
    if missing:
        checks.append(Check("Files", Status.WARN, f"{len(missing)} configured file(s) missing — run validate-media"))
    elif configured:
        checks.append(Check("Files", Status.OK, f"all local files present under {config.paths.media_root}"))
    return checks


def media_problems(config: Config, records: list) -> list[tuple[object, str]]:
    from .playback.base import MediaUnavailable
    from .playback.local import resolve_media_path

    problems = []
    for record in records:
        media = record.media_ref()
        if media is None or media.backend is not Backend.LOCAL:
            continue
        try:
            resolve_media_path(config.paths.media_root, media.ref)
        except MediaUnavailable as exc:
            problems.append((record, str(exc)))
    return problems


def check_shutdown(config: Config) -> Check:
    if not config.shutdown.enabled:
        return Check("Shutdown", Status.INFO, "long-press shutdown disabled in config")
    code, out = _run(
        [
            "busctl",
            "call",
            "org.freedesktop.login1",
            "/org/freedesktop/login1",
            "org.freedesktop.login1.Manager",
            "CanPowerOff",
        ]
    )
    if code == 127:
        return Check("Shutdown", Status.SKIP, "busctl not available")
    answer = re.search(r'"(\w+)"', out)
    value = answer.group(1) if answer else out[:40]
    if value == "yes":
        return Check("Shutdown", Status.OK, "this user may power off without a password (polkit)")
    return Check(
        "Shutdown",
        Status.WARN,
        f"CanPowerOff={value} — run as the service user and install deployment/50-record-console.rules",
    )


def check_service() -> Check:
    code, out = _run(["systemctl", "is-active", "record-console"])
    if code == 127:
        return Check("Service", Status.SKIP, "systemd not available")
    state = out.splitlines()[0] if out else "unknown"
    return Check("Service", Status.OK if state == "active" else Status.WARN, f"record-console.service is {state}")


def check_spotify(config: Config) -> Check:
    if not config.spotify.enabled:
        return Check("Spotify", Status.INFO, "disabled (optional; local playback is the default)")
    from .playback.soloist import soloist_build_info

    info = soloist_build_info(config.spotify)
    if not info.installed:
        return Check("Spotify", Status.FAIL, info.problem)
    if info.update_required:
        return Check("Spotify", Status.FAIL, info.problem or "build expired")
    if info.problem:
        return Check("Spotify", Status.WARN, info.problem)
    return Check("Spotify", Status.OK, f"Soloist build expires {info.expires} ({info.days_left} days left)")


def check_nfc(config: Config) -> Check:
    if not is_raspberry_pi():
        return Check("NFC", Status.SKIP, "not a Raspberry Pi")
    if service_active():
        return Check("NFC", Status.SKIP, "service is running and owns the reader (stop it to probe)")
    from .nfc import Pn532Reader, ReaderError

    reader = Pn532Reader(config.hardware.pins.nfc_cs)
    try:
        description = reader.open()
    except ReaderError as exc:
        return Check("NFC", Status.FAIL, str(exc))
    finally:
        reader.close()
    return Check("NFC", Status.OK, description)


def run_all(config: Config, *, probe_nfc: bool = False) -> list[Check]:
    checks = [check_system(), check_power(), check_thermal(), check_spi(), check_gpio()]
    if probe_nfc:
        checks.append(check_nfc(config))
    checks += check_audio(config)
    checks += check_database(config)
    checks += [check_shutdown(config), check_service(), check_spotify(config)]
    return checks
