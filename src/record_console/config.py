"""Typed, validated configuration.

The YAML file mirrors these dataclasses one-to-one. Unknown keys are rejected (a typo
such as ``removal_grace_msec`` must not silently fall back to a default), every value
is type- and range-checked, and errors name the exact path (``nfc.stable_reads``).
"""

from __future__ import annotations

import dataclasses
import ipaddress
import os
import types
import typing
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum, StrEnum
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml

ENV_CONFIG = "RECORD_CONSOLE_CONFIG"
SYSTEM_CONFIG = Path("/etc/record-console/config.yaml")
USER_CONFIG = Path("~/.config/record-console/config.yaml")

MAX_CONFIG_BYTES = 256 * 1024


class ConfigError(ValueError):
    """The configuration file is malformed or contains an invalid value."""


# --------------------------------------------------------------------------- enums


class InsertAction(StrEnum):
    PLAY_FROM_START = "play_from_start"


class RemovalAction(StrEnum):
    STOP = "stop"
    PAUSE = "pause"


class ResumePolicy(StrEnum):
    ONLY_WITH_BUTTON = "only_with_button"
    AUTO = "auto"


class TrackEndAction(StrEnum):
    STAY_SELECTED_STOPPED = "stay_selected_stopped"


class EncoderMode(StrEnum):
    FULL_STEP = "full_step"  # one detent per full quadrature cycle (most EC11, 20/20)
    HALF_STEP = "half_step"  # detents at both rest states (e.g. 30 detent / 15 pulse)


class LogFormat(StrEnum):
    TEXT = "text"
    JSON = "json"


class Board(StrEnum):
    PI_ZERO_2_W = "pi-zero-2w"
    PI_3B_PLUS = "pi-3b-plus"


# --------------------------------------------------------------------------- sections


@dataclass(frozen=True)
class PathsConfig:
    database: Path = Path("/var/lib/record-console/records.db")
    media_root: Path = Path("/var/lib/record-console/music")
    runtime_dir: Path = Path("/run/record-console")


@dataclass(frozen=True)
class NfcConfig:
    poll_interval_ms: int = 100
    read_timeout_ms: int = 100
    stable_reads: int = 3
    removal_grace_ms: int = 650
    swap_grace_ms: int = 150
    reconnect_initial_ms: int = 500
    reconnect_max_ms: int = 30_000


@dataclass(frozen=True)
class BehaviorConfig:
    insert_action: InsertAction = InsertAction.PLAY_FROM_START
    removal_action: RemovalAction = RemovalAction.STOP
    same_tag_retrigger: bool = False
    resume_after_pause_on_same_tag: ResumePolicy = ResumePolicy.ONLY_WITH_BUTTON
    track_end_action: TrackEndAction = TrackEndAction.STAY_SELECTED_STOPPED
    playback_retry_delays_ms: tuple[int, ...] = (1_000, 3_000, 8_000)


@dataclass(frozen=True)
class ControlsConfig:
    long_press_shutdown_ms: int = 3_000
    hold_feedback_ms: int = 1_000
    button_debounce_ms: int = 25
    encoder_volume_step: int = 4
    encoder_mode: EncoderMode = EncoderMode.FULL_STEP
    encoder_reverse: bool = False
    min_volume: int = 0
    max_volume: int = 85
    default_volume: int = 40
    volume_save_delay_ms: int = 5_000


@dataclass(frozen=True)
class LedConfig:
    max_brightness: float = 0.6
    gamma: float = 2.2
    pwm_frequency_hz: int = 400
    active_high: bool = True


@dataclass(frozen=True)
class PinsConfig:
    """BCM GPIO numbers. Defaults match HARDWARE_DESIGN.md Rev A."""

    nfc_cs: int = 5
    encoder_a: int = 22
    encoder_b: int = 23
    encoder_button: int = 27
    led: int = 25
    tonearm_hall: int = 17


@dataclass(frozen=True)
class HardwareConfig:
    board: Board = Board.PI_ZERO_2_W
    pins: PinsConfig = field(default_factory=PinsConfig)


@dataclass(frozen=True)
class LocalPlaybackConfig:
    mpv_path: str = "mpv"
    #: mpv ``--audio-device`` value, e.g. ``alsa/recordconsole``. ``auto`` = system default.
    audio_device: str = "auto"
    extra_args: tuple[str, ...] = ()
    ipc_timeout_ms: int = 2_000
    restart_backoff_max_ms: int = 60_000


@dataclass(frozen=True)
class PlaybackConfig:
    local: LocalPlaybackConfig = field(default_factory=LocalPlaybackConfig)


@dataclass(frozen=True)
class SpotifyConfig:
    enabled: bool = False
    #: Loopback only. The Soloist WebSocket API has no authentication of any kind.
    ws_url: str = "ws://127.0.0.1:8765"
    binary_path: Path = Path("/usr/local/bin/soloist")
    command_timeout_ms: int = 3_000
    build_lifetime_days: int = 90
    expiry_warning_days: int = 21


@dataclass(frozen=True)
class TonearmConfig:
    enabled: bool = False
    #: Most Hall switches pull the line low when the magnet (arm on record) is near.
    active_low: bool = True
    debounce_ms: int = 60


@dataclass(frozen=True)
class ShutdownConfig:
    enabled: bool = True
    command: tuple[str, ...] = ("/usr/bin/systemctl", "poweroff")


@dataclass(frozen=True)
class LoggingConfig:
    level: str = "INFO"
    format: LogFormat = LogFormat.TEXT


@dataclass(frozen=True)
class Config:
    paths: PathsConfig = field(default_factory=PathsConfig)
    nfc: NfcConfig = field(default_factory=NfcConfig)
    behavior: BehaviorConfig = field(default_factory=BehaviorConfig)
    controls: ControlsConfig = field(default_factory=ControlsConfig)
    led: LedConfig = field(default_factory=LedConfig)
    hardware: HardwareConfig = field(default_factory=HardwareConfig)
    playback: PlaybackConfig = field(default_factory=PlaybackConfig)
    spotify: SpotifyConfig = field(default_factory=SpotifyConfig)
    tonearm: TonearmConfig = field(default_factory=TonearmConfig)
    shutdown: ShutdownConfig = field(default_factory=ShutdownConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)
    #: Where this config was loaded from (``None`` for built-in defaults).
    source: Path | None = field(default=None, compare=False)


# --------------------------------------------------------------------------- loading


def resolve_config_path(explicit: str | os.PathLike[str] | None = None) -> Path | None:
    """Pick the config file: ``--config`` > ``$RECORD_CONSOLE_CONFIG`` > /etc > ~/.config."""
    if explicit:
        return Path(explicit).expanduser()
    if env := os.environ.get(ENV_CONFIG):
        return Path(env).expanduser()
    for candidate in (SYSTEM_CONFIG, USER_CONFIG.expanduser()):
        if candidate.is_file():
            return candidate
    return None


def load_config(path: str | os.PathLike[str] | None = None) -> Config:
    """Load and validate a YAML config. ``None`` returns the validated defaults."""
    if path is None:
        return validate(Config())
    path = Path(path).expanduser()
    try:
        if path.stat().st_size > MAX_CONFIG_BYTES:
            raise ConfigError(f"{path}: file is larger than {MAX_CONFIG_BYTES // 1024} KiB")
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ConfigError(f"{path}: config file not found") from None
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigError(f"{path}: cannot read config ({exc})") from None
    return parse_config(text, base_dir=path.parent, source=path)


def parse_config(text: str, *, base_dir: Path | None = None, source: Path | None = None) -> Config:
    """Parse YAML text into a validated :class:`Config`."""
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        where = getattr(exc, "problem_mark", None)
        line = f" (line {where.line + 1})" if where is not None else ""
        raise ConfigError(f"config is not valid YAML{line}") from None
    if data is None:
        data = {}
    if not isinstance(data, Mapping):
        raise ConfigError("config must be a mapping of sections (e.g. 'nfc:', 'controls:')")
    config = _build(Config, data, "")
    config = dataclasses.replace(config, source=source)
    if base_dir is not None:
        config = _resolve_relative_paths(config, base_dir)
    return validate(config)


def _build(cls: type, data: Mapping[str, Any], path: str) -> Any:
    hints = typing.get_type_hints(cls)
    known = {f.name for f in dataclasses.fields(cls) if f.name != "source"}
    unknown = sorted(set(map(str, data)) - known)
    if unknown:
        where = path or "top level"
        raise ConfigError(f"{where}: unknown key(s) {', '.join(unknown)}")
    kwargs = {}
    for name, value in data.items():
        kwargs[name] = _coerce(hints[name], value, f"{path}.{name}" if path else name)
    return cls(**kwargs)


def _coerce(tp: Any, value: Any, path: str) -> Any:
    origin = typing.get_origin(tp)
    if origin in (typing.Union, types.UnionType):
        args = typing.get_args(tp)
        if value is None and type(None) in args:
            return None
        (inner,) = [a for a in args if a is not type(None)]
        return _coerce(inner, value, path)
    if dataclasses.is_dataclass(tp):
        if not isinstance(value, Mapping):
            raise ConfigError(f"{path}: expected a mapping")
        return _build(tp, value, path)
    if origin is tuple:
        (item_type, _ellipsis) = typing.get_args(tp)
        if not isinstance(value, list):
            raise ConfigError(f"{path}: expected a list")
        return tuple(_coerce(item_type, v, f"{path}[{i}]") for i, v in enumerate(value))
    if isinstance(tp, type) and issubclass(tp, Enum):
        try:
            return tp(value)
        except ValueError:
            choices = ", ".join(repr(m.value) for m in tp)  # type: ignore[attr-defined]
            raise ConfigError(f"{path}: {value!r} is not one of {choices}") from None
    if tp is bool:
        if not isinstance(value, bool):
            raise ConfigError(f"{path}: expected true or false")
        return value
    if tp is int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ConfigError(f"{path}: expected a whole number")
        return value
    if tp is float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ConfigError(f"{path}: expected a number")
        return float(value)
    if tp is str:
        if not isinstance(value, str):
            raise ConfigError(f"{path}: expected text")
        return value
    if tp is Path:
        if not isinstance(value, str) or not value.strip():
            raise ConfigError(f"{path}: expected a file system path")
        if "\x00" in value:
            raise ConfigError(f"{path}: path contains a NUL byte")
        return Path(value).expanduser()
    raise ConfigError(f"{path}: unsupported type {tp!r}")  # pragma: no cover


def _resolve_relative_paths(config: Config, base_dir: Path) -> Config:
    def fix(p: Path) -> Path:
        return p if p.is_absolute() else (base_dir / p).resolve()

    paths = config.paths
    spotify = config.spotify
    return dataclasses.replace(
        config,
        paths=dataclasses.replace(
            paths,
            database=fix(paths.database),
            media_root=fix(paths.media_root),
            runtime_dir=fix(paths.runtime_dir),
        ),
        spotify=dataclasses.replace(spotify, binary_path=fix(spotify.binary_path)),
    )


# --------------------------------------------------------------------------- validation

#: BCM pins the firmware must never claim for buttons/LEDs: ID EEPROM (0, 1),
#: SPI0 incl. hardware chip selects (7-11) and the I²S/PCM block (18-21).
RESERVED_PINS: dict[int, str] = {
    0: "ID EEPROM",
    1: "ID EEPROM",
    7: "SPI0 CE1",
    8: "SPI0 CE0",
    9: "SPI0 MISO",
    10: "SPI0 MOSI",
    11: "SPI0 SCLK",
    18: "I²S BCLK",
    19: "I²S LRCLK",
    20: "I²S DIN",
    21: "I²S DOUT",
}

_LOOPBACK_NAMES = {"localhost"}
_FORBIDDEN_MPV_ARGS = (
    "--input-ipc-server",
    "--script",
    "--config-dir",
    "--include",
    "--ytdl",
    "--playlist",
    "--loop",
    "--idle",
    "--load-scripts",
    "--input-conf",
)


def _check(condition: bool, message: str) -> None:
    if not condition:
        raise ConfigError(message)


def _check_range(path: str, value: float, lo: float, hi: float) -> None:
    _check(lo <= value <= hi, f"{path}: {value} is outside the allowed range {lo}–{hi}")


def is_loopback_ws_url(url: str) -> bool:
    """True when ``url`` is a ``ws://`` URL whose host is a loopback address."""
    try:
        parts = urlsplit(url)
        host = parts.hostname
        _ = parts.port  # raises ValueError on a malformed port
    except ValueError:
        return False
    if parts.scheme != "ws" or not host:
        return False
    if host in _LOOPBACK_NAMES:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def validate(config: Config) -> Config:
    """Cross-field checks. Returns the config unchanged or raises :class:`ConfigError`."""
    n = config.nfc
    _check_range("nfc.poll_interval_ms", n.poll_interval_ms, 20, 1_000)
    _check_range("nfc.read_timeout_ms", n.read_timeout_ms, 10, 1_000)
    _check_range("nfc.stable_reads", n.stable_reads, 1, 20)
    _check_range("nfc.removal_grace_ms", n.removal_grace_ms, 100, 10_000)
    _check_range("nfc.swap_grace_ms", n.swap_grace_ms, 0, 5_000)
    _check_range("nfc.reconnect_initial_ms", n.reconnect_initial_ms, 100, 60_000)
    _check_range("nfc.reconnect_max_ms", n.reconnect_max_ms, n.reconnect_initial_ms, 600_000)
    _check(
        n.removal_grace_ms >= 2 * n.poll_interval_ms,
        "nfc.removal_grace_ms must be at least two poll intervals, otherwise a single missed read would stop the music",
    )

    b = config.behavior
    _check(len(b.playback_retry_delays_ms) <= 10, "behavior.playback_retry_delays_ms: at most 10 retries")
    for i, d in enumerate(b.playback_retry_delays_ms):
        _check_range(f"behavior.playback_retry_delays_ms[{i}]", d, 100, 300_000)

    c = config.controls
    _check_range("controls.long_press_shutdown_ms", c.long_press_shutdown_ms, 1_000, 15_000)
    _check_range("controls.hold_feedback_ms", c.hold_feedback_ms, 200, c.long_press_shutdown_ms - 100)
    _check_range("controls.button_debounce_ms", c.button_debounce_ms, 1, 200)
    _check_range("controls.encoder_volume_step", c.encoder_volume_step, 1, 25)
    _check_range("controls.min_volume", c.min_volume, 0, 99)
    _check_range("controls.max_volume", c.max_volume, c.min_volume + 1, 100)
    _check_range("controls.default_volume", c.default_volume, c.min_volume, c.max_volume)
    _check_range("controls.volume_save_delay_ms", c.volume_save_delay_ms, 0, 600_000)

    led = config.led
    _check_range("led.max_brightness", led.max_brightness, 0.01, 1.0)
    _check_range("led.gamma", led.gamma, 1.0, 3.0)
    _check_range("led.pwm_frequency_hz", led.pwm_frequency_hz, 50, 10_000)

    pins = dataclasses.asdict(config.hardware.pins)
    seen: dict[int, str] = {}
    for name, pin in pins.items():
        path = f"hardware.pins.{name}"
        _check_range(path, pin, 0, 27)
        _check(pin not in RESERVED_PINS, f"{path}: GPIO{pin} is reserved for {RESERVED_PINS.get(pin)}")
        _check(pin not in seen, f"{path}: GPIO{pin} is already used by hardware.pins.{seen.get(pin)}")
        seen[pin] = name

    local = config.playback.local
    _check(bool(local.mpv_path.strip()), "playback.local.mpv_path must not be empty")
    _check(bool(local.audio_device.strip()), "playback.local.audio_device must not be empty")
    for i, arg in enumerate(local.extra_args):
        path = f"playback.local.extra_args[{i}]"
        _check(arg.startswith("--"), f"{path}: options must start with '--'")
        _check(
            not arg.split("=", 1)[0].startswith(_FORBIDDEN_MPV_ARGS),
            f"{path}: {arg.split('=', 1)[0]} is managed by record-console and may not be overridden",
        )
    _check_range("playback.local.ipc_timeout_ms", local.ipc_timeout_ms, 200, 30_000)
    _check_range("playback.local.restart_backoff_max_ms", local.restart_backoff_max_ms, 1_000, 600_000)

    s = config.spotify
    _check(
        is_loopback_ws_url(s.ws_url),
        "spotify.ws_url must be a ws:// URL on a loopback address (127.0.0.1, ::1 or "
        "localhost): the Soloist WebSocket API has no authentication",
    )
    _check_range("spotify.command_timeout_ms", s.command_timeout_ms, 200, 30_000)
    _check_range("spotify.build_lifetime_days", s.build_lifetime_days, 1, 3_650)
    _check_range("spotify.expiry_warning_days", s.expiry_warning_days, 0, 365)

    _check_range("tonearm.debounce_ms", config.tonearm.debounce_ms, 1, 1_000)

    sd = config.shutdown
    _check(len(sd.command) > 0, "shutdown.command must not be empty")
    _check(all(part and "\x00" not in part for part in sd.command), "shutdown.command has an empty part")

    level = config.logging.level.upper()
    _check(
        level in {"DEBUG", "INFO", "WARNING", "ERROR"},
        "logging.level must be DEBUG, INFO, WARNING or ERROR",
    )
    return config
