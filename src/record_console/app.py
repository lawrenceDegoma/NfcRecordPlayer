"""Wiring and lifecycle: build the console from config, run it, shut it down cleanly.

Startup order matters: backends and volume first, then ``Booted``, then the NFC
worker — so a record that is already mounted at power-on is detected after the usual
stable-read debounce and plays exactly once.
"""

from __future__ import annotations

import logging
import signal
import sqlite3
import subprocess
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .config import Config
from .controls import ButtonInterpreter, ControlsAdapter, GpioControls, SimulatedControls, TonearmInterpreter
from .db import Repository
from .detector import DetectorSettings, TagDetector
from .engine import Engine
from .indicators import GpioLed, Indicator, LedAnimator, RecordingIndicator
from .models import Backend, Booted, ConsoleState, Event, ShutdownRequested, TagPlaced, TagProblem
from .nfc import FakeNFCReader, NfcMonitor, Pn532Reader, TagReader
from .playback.base import MediaUnavailable, PlaybackBackend
from .playback.fake import FakeBackend
from .playback.local import LocalBackend, resolve_media_path
from .playback.router import PlaybackRouter
from .state_machine import Policy, StateMachine
from .telemetry import sd_notify

log = logging.getLogger(__name__)

VOLUME_KEY = "volume"


# --------------------------------------------------------------------------- collaborators


class CatalogResolver:
    """uid → :class:`TagPlaced`, explaining precisely why a record can't play."""

    def __init__(
        self,
        repo: Repository,
        *,
        media_root: Path,
        enabled_backends: set[Backend],
        check_files: bool = True,
    ):
        self._repo = repo
        self._media_root = media_root
        self._enabled = enabled_backends
        self._check_files = check_files

    def __call__(self, uid: str) -> TagPlaced:
        try:
            record = self._repo.get_by_uid(uid)
        except sqlite3.Error as exc:
            log.error("catalog lookup failed: %s", exc)
            return TagPlaced(uid, None, None, TagProblem.UNKNOWN_TAG)
        if record is None:
            return TagPlaced(uid, None, None, TagProblem.UNKNOWN_TAG)
        if not record.enabled:
            return TagPlaced(uid, record, None, TagProblem.RECORD_DISABLED)
        media = record.media_ref()
        if media is None:
            return TagPlaced(uid, record, None, TagProblem.UNCONFIGURED_MEDIA)
        if media.backend not in self._enabled:
            return TagPlaced(uid, record, media, TagProblem.BACKEND_DISABLED)
        if media.backend is Backend.LOCAL and self._check_files:
            try:
                resolve_media_path(self._media_root, media.ref)
            except MediaUnavailable as exc:
                log.warning("%s: %s", record.label, exc)
                return TagPlaced(uid, record, media, TagProblem.MEDIA_MISSING)
        return TagPlaced(uid, record, media)


class SettingsVolumeStore:
    def __init__(self, repo: Repository):
        self._repo = repo

    def load(self) -> int | None:
        raw = self._repo.get_setting(VOLUME_KEY)
        try:
            return int(raw) if raw is not None else None
        except ValueError:
            return None

    def save(self, level: int) -> None:
        self._repo.set_setting(VOLUME_KEY, str(level))


def run_poweroff(command: tuple[str, ...]) -> bool:
    """Ask the OS to power off via the narrowly-authorised command (polkit rule)."""
    try:
        result = subprocess.run(list(command), capture_output=True, text=True, timeout=30, check=False)  # noqa: S603
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.error("poweroff command failed to run: %s", exc)
        return False
    if result.returncode != 0:
        log.error("poweroff refused (exit %d): %s", result.returncode, result.stderr.strip()[:200])
        return False
    return True


# --------------------------------------------------------------------------- assembly


@dataclass
class Console:
    config: Config
    repo: Repository
    engine: Engine
    monitor: NfcMonitor
    controls: ControlsAdapter
    router: PlaybackRouter
    indicator: Indicator
    poweroff: Callable[[tuple[str, ...]], bool] = run_poweroff
    #: Simulation handles (``None`` on hardware).
    fake_reader: FakeNFCReader | None = None
    fake_controls: SimulatedControls | None = None
    fake_backend: FakeBackend | None = None
    _stop: threading.Event = field(default_factory=threading.Event)

    def post(self, event: Event) -> bool:
        return self.engine.post(event)

    def start(self) -> None:
        """Bring up backends, announce boot, then start polling and listening."""
        self.router.start()
        # Controls first: the tonearm's initial level must be known before a record
        # that is already mounted gets confirmed by the NFC worker.
        self.controls.start(self.engine.post)
        self.engine.post(Booted())
        self.engine.pump()
        self.monitor.start()
        sd_notify("READY=1\nSTATUS=Ready for a record")
        log.info("record console ready")

    def run(self, *, install_signals: bool = True) -> int:
        """Run until shutdown. Returns the process exit code."""
        if install_signals:
            self._install_signal_handlers()
        self.start()
        reason = "exit"
        try:
            reason = self.engine.run(self._stop)
        finally:
            sd_notify("STOPPING=1\nSTATUS=Shutting down")
            self.close()
        if reason == "poweroff" and self.config.shutdown.enabled:
            log.warning("requesting system power-off")
            if not self.poweroff(self.config.shutdown.command):
                return 3  # non-zero so systemd restarts the service rather than leaving it dead
        return 0

    def close(self) -> None:
        """Release everything in reverse order; safe to call more than once."""
        for step, fn in (
            ("nfc", self.monitor.stop),
            ("controls", self.controls.close),
            ("engine", self.engine.drain_shutdown),
            ("playback", self.router.close),
            ("database", self.repo.close),
            ("led", self.indicator.close),
        ):
            try:
                fn()
            except Exception:
                log.exception("error while closing %s", step)

    def request_stop(self, *, poweroff: bool = False, reason: str = "") -> None:
        if not self.engine.post(ShutdownRequested(poweroff, reason)):
            self._stop.set()

    def _install_signal_handlers(self) -> None:
        def handler(signum: int, _frame: object) -> None:
            self.request_stop(reason=signal.Signals(signum).name)

        signal.signal(signal.SIGTERM, handler)
        signal.signal(signal.SIGINT, handler)


def build_console(
    config: Config,
    *,
    simulate: bool,
    repo: Repository | None = None,
    player: str = "auto",
    check_files: bool | None = None,
    on_change: Callable[[ConsoleState, Event], None] | None = None,
    indicator: Indicator | None = None,
    clock_ms: Callable[[], int] | None = None,
) -> Console:
    """Assemble a console. ``simulate`` swaps every hardware part for a fake."""
    repo = repo or Repository.open(config.paths.database)
    volume_store = SettingsVolumeStore(repo)
    controls_cfg = config.controls

    # --- playback
    fake_backend: FakeBackend | None = None
    backends: dict[Backend, PlaybackBackend] = {}
    use_fake_player = player == "fake" or (simulate and player == "auto")
    saved_volume = volume_store.load()
    volume = saved_volume if saved_volume is not None else controls_cfg.default_volume
    if use_fake_player:
        fake_backend = FakeBackend(name="local")
        backends[Backend.LOCAL] = fake_backend
    else:
        backends[Backend.LOCAL] = LocalBackend(
            config.playback.local,
            media_root=config.paths.media_root,
            runtime_dir=config.paths.runtime_dir,
            initial_volume=volume,
        )
    if config.spotify.enabled and not use_fake_player:
        from .playback.soloist import SoloistBackend

        backends[Backend.SPOTIFY] = SoloistBackend(config.spotify)
    router = PlaybackRouter(backends)

    # --- state
    policy = Policy.from_config(config.behavior, controls_cfg, tonearm_enabled=config.tonearm.enabled)
    machine = StateMachine(policy)
    fake_controls: SimulatedControls | None = None
    controls: ControlsAdapter
    if simulate:
        fake_controls = SimulatedControls()
        controls = fake_controls
    else:
        controls = GpioControls(config.hardware.pins, controls_cfg, config.tonearm)
    state = machine.initial_state(volume)

    # --- LED
    if indicator is None:
        hold_ramp = controls_cfg.long_press_shutdown_ms - controls_cfg.hold_feedback_ms
        if simulate:
            indicator = RecordingIndicator()
        else:
            indicator = LedAnimator(GpioLed(config.hardware.pins.led, config.led), config.led, hold_ramp_ms=hold_ramp)

    resolver = CatalogResolver(
        repo,
        media_root=config.paths.media_root,
        enabled_backends=set(backends),
        check_files=(not use_fake_player) if check_files is None else check_files,
    )
    engine = Engine(
        machine=machine,
        state=state,
        router=router,
        resolver=resolver,
        indicator=indicator,
        button=ButtonInterpreter.from_config(controls_cfg),
        tonearm=TonearmInterpreter(config.tonearm.debounce_ms, initial_down=True) if config.tonearm.enabled else None,
        volume_store=volume_store,
        volume_save_delay_ms=controls_cfg.volume_save_delay_ms,
        on_change=on_change,
        **({"clock_ms": clock_ms} if clock_ms else {}),
    )

    # --- NFC
    fake_reader: FakeNFCReader | None = None
    reader_factory: Callable[[], TagReader]
    if simulate:
        fake_reader = FakeNFCReader()
        reader_factory = lambda: fake_reader  # noqa: E731
    else:
        cs_pin = config.hardware.pins.nfc_cs
        reader_factory = lambda: Pn532Reader(cs_pin)  # noqa: E731
    nfc = config.nfc
    monitor = NfcMonitor(
        reader_factory,
        TagDetector(DetectorSettings.from_config(nfc)),
        engine.post,
        poll_interval_ms=nfc.poll_interval_ms,
        read_timeout_ms=nfc.read_timeout_ms,
        reconnect_initial_ms=nfc.reconnect_initial_ms,
        reconnect_max_ms=nfc.reconnect_max_ms,
        **({"clock_ms": clock_ms} if clock_ms else {}),
    )
    return Console(
        config=config,
        repo=repo,
        engine=engine,
        monitor=monitor,
        controls=controls,
        router=router,
        indicator=indicator,
        fake_reader=fake_reader,
        fake_controls=fake_controls,
        fake_backend=fake_backend,
    )


__all__ = ["CatalogResolver", "Console", "SettingsVolumeStore", "build_console", "run_poweroff"]
