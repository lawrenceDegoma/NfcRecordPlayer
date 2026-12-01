"""NFC tag readers and the polling worker that feeds the detector.

``NfcMonitor`` owns the only thread that talks to the reader. It polls, runs the
:class:`~record_console.detector.TagDetector`, and posts *debounced* events to the
engine. When the reader stops answering it reports one ``ReaderFault``, then retries
with exponential backoff — sleeping, never spinning — and reports ``ReaderRecovered``.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Protocol

from .detector import DetectorSettings, TagDetector
from .models import Event, InvalidUID, ReaderFault, ReaderRecovered, RecordPlaced, normalize_uid, redact_uid
from .playback.base import Backoff

log = logging.getLogger(__name__)


class ReaderError(Exception):
    """The reader failed to initialise or a read failed at the transport level."""


class TagReader(Protocol):
    def open(self) -> str:
        """Initialise the hardware; return a short description (e.g. firmware)."""

    def read_uid(self, timeout_s: float) -> str | None:
        """One poll: the normalized UID in the field, or ``None``."""

    def close(self) -> None: ...


# --------------------------------------------------------------------------- PN532


class Pn532Reader:
    """Adafruit PN532 over SPI0 with a software chip select (default GPIO5 / pin 29).

    Uses ``adafruit-circuitpython-pn532`` through Blinka. Set the breakout's interface
    switches/jumpers to **SPI** (labels differ between clone boards).
    """

    def __init__(self, cs_pin: int = 5):
        self._cs_pin = cs_pin
        self._pn532 = None
        self._spi = None
        self._cs = None

    def open(self) -> str:
        try:
            import board  # type: ignore[import-not-found]
            import busio  # type: ignore[import-not-found]
            import digitalio  # type: ignore[import-not-found]
            from adafruit_pn532.spi import PN532_SPI  # type: ignore[import-not-found]
        except ImportError as exc:
            raise ReaderError(f"PN532 libraries missing ({exc.name}); install the 'hardware' extra") from None
        try:
            self._spi = busio.SPI(board.SCK, board.MOSI, board.MISO)
            self._cs = digitalio.DigitalInOut(getattr(board, f"D{self._cs_pin}"))
            self._pn532 = PN532_SPI(self._spi, self._cs, debug=False)
            ic, ver, rev, _support = self._pn532.firmware_version
            self._pn532.SAM_configuration()
        except Exception as exc:  # the library raises RuntimeError/OSError/ValueError
            self.close()
            raise ReaderError(f"PN532 did not respond on SPI (CS GPIO{self._cs_pin}): {exc}") from None
        return f"PN5{ic:02X} firmware {ver}.{rev}"

    def read_uid(self, timeout_s: float) -> str | None:
        if self._pn532 is None:
            raise ReaderError("reader is not open")
        try:
            raw = self._pn532.read_passive_target(timeout=timeout_s)
        except Exception as exc:
            raise ReaderError(f"PN532 read failed: {exc}") from None
        if not raw:
            return None
        try:
            return normalize_uid(bytes(raw))
        except InvalidUID:
            log.debug("ignoring tag with non-ISO14443 UID length %d", len(raw))
            return None

    def close(self) -> None:
        for part in (self._cs, self._spi):
            if part is not None:
                try:
                    part.deinit()
                except Exception:  # pragma: no cover - best effort
                    pass
        self._pn532 = self._spi = self._cs = None


# --------------------------------------------------------------------------- fake


class FakeNFCReader:
    """Scriptable reader for tests and the simulator.

    ``present`` is the tag in the field. ``dropouts`` makes the next N reads miss it
    (antenna/magnet glitches). ``broken`` makes ``open``/``read_uid`` raise.
    """

    def __init__(self) -> None:
        self.present: str | None = None
        self.dropouts = 0
        self.broken = False
        self.opened = 0
        self.reads = 0
        self.is_open = False

    def place(self, uid: str) -> None:
        self.present = normalize_uid(uid)

    def remove(self) -> None:
        self.present = None

    def open(self) -> str:
        if self.broken:
            raise ReaderError("simulated reader unplugged")
        self.opened += 1
        self.is_open = True
        return "simulated PN532"

    def read_uid(self, timeout_s: float) -> str | None:
        self.reads += 1
        if self.broken:
            self.is_open = False
            raise ReaderError("simulated SPI failure")
        if self.dropouts > 0:
            self.dropouts -= 1
            return None
        return self.present

    def close(self) -> None:
        self.is_open = False


# --------------------------------------------------------------------------- monitor


class NfcMonitor:
    """Polling worker. ``poll_once`` is the unit of work (and of testing)."""

    #: Consecutive read errors tolerated before the reader is declared faulty. A single
    #: SPI hiccup shouldn't blink the fault LED or drop the current record.
    ERROR_TOLERANCE = 3

    def __init__(
        self,
        reader_factory: Callable[[], TagReader],
        detector: TagDetector,
        post: Callable[[Event], object],
        *,
        clock_ms: Callable[[], int] = lambda: time.monotonic_ns() // 1_000_000,
        poll_interval_ms: int = 100,
        read_timeout_ms: int = 100,
        reconnect_initial_ms: int = 500,
        reconnect_max_ms: int = 30_000,
    ):
        self._factory = reader_factory
        self.detector = detector
        self._post = post
        self._clock = clock_ms
        self._interval = poll_interval_ms
        self._read_timeout_s = read_timeout_ms / 1000
        self._backoff = Backoff(reconnect_initial_ms, reconnect_max_ms)
        self._reader: TagReader | None = None
        self._faulted = False
        self._errors = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.description = ""

    @property
    def faulted(self) -> bool:
        return self._faulted

    # ----------------------------------------------------------------- thread

    def start(self) -> None:
        self._thread = threading.Thread(target=self.run, name="nfc", daemon=True)
        self._thread.start()

    def run(self) -> None:
        while not self._stop.is_set():
            try:
                delay_ms = self.poll_once()
            except Exception:  # pragma: no cover - keep the worker alive no matter what
                log.exception("unexpected NFC worker error")
                delay_ms = 1_000
            self._stop.wait(delay_ms / 1000)
        self._close_reader()

    def stop(self) -> None:
        """Stop polling and always release the reader (idempotent)."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=3)
            if self._thread.is_alive():  # pragma: no cover - a read is wedged in the driver
                log.warning("NFC worker did not stop within 3 s")
                return
        self._close_reader()

    # ----------------------------------------------------------------- one poll

    def poll_once(self) -> int:
        """Open if needed, read once, feed the detector. Returns ms until next poll."""
        now = self._clock()
        if self._reader is None:
            wait = self._backoff.wait_ms(now)
            if wait:
                return wait
            reader = self._factory()
            try:
                self.description = reader.open()
            except ReaderError as exc:
                return self._fault(now, str(exc))
            self._reader = reader
            self._errors = 0
            self._backoff.succeeded()
            log.info("NFC reader ready: %s", self.description)
            if self._faulted:
                self._faulted = False
                self.detector.recover(self._clock())
                self._post(ReaderRecovered())

        started = self._clock()
        try:
            uid = self._reader.read_uid(self._read_timeout_s)
        except ReaderError as exc:
            self._errors += 1
            if self._errors < self.ERROR_TOLERANCE:
                log.debug("transient NFC read error %d/%d: %s", self._errors, self.ERROR_TOLERANCE, exc)
                return self._interval
            self._close_reader()
            return self._fault(self._clock(), str(exc))
        self._errors = 0
        now = self._clock()
        for event in self.detector.observe(now, uid):
            log.debug("detector %s uid=%s", type(event).__name__, redact_uid(event.uid))
            self._post(event)
        return max(0, self._interval - (now - started))

    def _fault(self, now: int, reason: str) -> int:
        delay = self._backoff.failed(now)
        if not self._faulted:
            self._faulted = True
            self.detector.fault()
            log.warning("NFC reader fault: %s (retrying with backoff)", reason)
            self._post(ReaderFault(reason))
        else:
            log.debug("NFC reader still unavailable: %s; next try in %d ms", reason, delay)
        return delay

    def _close_reader(self) -> None:
        reader, self._reader = self._reader, None
        if reader is not None:
            try:
                reader.close()
            except Exception:  # pragma: no cover
                log.debug("error closing reader", exc_info=True)


# --------------------------------------------------------------------------- enrollment helpers


def wait_for_tag(
    reader: TagReader,
    settings: DetectorSettings,
    *,
    timeout_s: float,
    poll_interval_ms: int = 100,
    read_timeout_ms: int = 100,
    clock_ms: Callable[[], int] = lambda: time.monotonic_ns() // 1_000_000,
    sleep: Callable[[float], None] = time.sleep,
) -> str | None:
    """Block until one tag is *stably* present (same rules as playback)."""
    detector = TagDetector(settings)
    deadline = clock_ms() + int(timeout_s * 1000)
    while clock_ms() < deadline:
        uid = reader.read_uid(read_timeout_ms / 1000)
        for event in detector.observe(clock_ms(), uid):
            if isinstance(event, RecordPlaced):
                return event.uid
        sleep(poll_interval_ms / 1000)
    return None


def wait_for_removal(
    reader: TagReader,
    settings: DetectorSettings,
    *,
    timeout_s: float,
    poll_interval_ms: int = 100,
    read_timeout_ms: int = 100,
    clock_ms: Callable[[], int] = lambda: time.monotonic_ns() // 1_000_000,
    sleep: Callable[[float], None] = time.sleep,
) -> bool:
    """Block until the field has been empty for the removal grace period."""
    deadline = clock_ms() + int(timeout_s * 1000)
    last_seen = clock_ms()
    while clock_ms() < deadline:
        if reader.read_uid(read_timeout_ms / 1000) is not None:
            last_seen = clock_ms()
        elif clock_ms() - last_seen >= settings.removal_grace_ms:
            return True
        sleep(poll_interval_ms / 1000)
    return False
