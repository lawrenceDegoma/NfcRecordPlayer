"""Test helpers: a fake monotonic clock and a deterministic whole-console rig."""

from __future__ import annotations

import dataclasses
from pathlib import Path

from record_console.app import Console, build_console
from record_console.config import Config
from record_console.db import Repository
from record_console.indicators import RecordingIndicator
from record_console.models import Booted, ConsoleState, SelectionStatus

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "records.csv"


def sim_tag(number: int) -> str:
    """Test-only tag UIDs. They begin with 0xF0, so they can never collide with a real
    NXP NTAG213 (manufacturer byte 0x04). They are fixtures, not enrolled tags."""
    return f"F0{number:012X}"


UNKNOWN_UID = "F0DEADBEEF0000"


class FakeClock:
    def __init__(self, start_ms: int = 1_000_000):
        self.now_ms = start_ms

    def __call__(self) -> int:
        return self.now_ms

    def advance(self, ms: int) -> None:
        self.now_ms += ms


def configured_repo(rows) -> Repository:
    """In-memory catalog where every record has a test tag and a media reference."""
    r = Repository.open(":memory:")
    r.seed(rows)
    for record in r.list_records():
        r.assign_tag(record.slug, sim_tag(record.number))
        r.set_media(record.slug, local_file=f"{record.slug}.flac")
    return r


class Rig:
    """Drives the real engine, detector and state machine with fakes and a fake clock.

    Nothing runs on background threads: :meth:`advance` moves time forward in small
    ticks, polls the NFC monitor whenever a poll is due and pumps the engine.
    """

    def __init__(self, config: Config, repo: Repository, clock: FakeClock, *, check_files: bool = False):
        self.clock = clock
        self.repo = repo
        self.indicator = RecordingIndicator()
        self.console: Console = build_console(
            config,
            simulate=True,
            repo=repo,
            player="fake",
            check_files=check_files,
            indicator=self.indicator,
            clock_ms=clock,
        )
        self.powered_off: list[tuple[str, ...]] = []
        self.console.poweroff = lambda cmd: self.powered_off.append(cmd) or True
        self.reader = self.console.fake_reader
        self.controls = self.console.fake_controls
        self.backend = self.console.fake_backend
        self.engine = self.console.engine
        self._next_poll = clock()
        self.polls = 0

    # ----------------------------------------------------------------- driving

    def boot(self) -> Rig:
        self.console.router.start()
        self.controls.start(self.engine.post)
        self.engine.post(Booted())
        self.engine.pump()
        return self

    def advance(self, ms: int, *, tick: int = 10) -> None:
        end = self.clock() + ms
        while self.clock() < end:
            self.clock.advance(min(tick, end - self.clock()))
            if self.clock() >= self._next_poll:
                delay = self.console.monitor.poll_once()
                self.polls += 1
                self._next_poll = self.clock() + max(delay, 1)
            self.engine.pump()

    def place(self, number: int, settle_ms: int = 600) -> None:
        self.reader.place(sim_tag(number))
        self.advance(settle_ms)

    def remove(self, settle_ms: int = 1_000) -> None:
        self.reader.remove()
        self.advance(settle_ms)

    def press(self, hold_ms: int = 120) -> None:
        self.controls.button(True)
        self.advance(hold_ms)
        self.controls.button(False)
        self.advance(100)

    def turn(self, steps: int) -> None:
        self.controls.turn(steps)
        self.advance(10)

    # ----------------------------------------------------------------- inspection

    @property
    def state(self) -> ConsoleState:
        return self.engine.state

    @property
    def status(self) -> SelectionStatus | None:
        sel = self.state.selection
        return sel.status if sel else None

    def plays(self) -> list[str]:
        return [c[1] for c in self.backend.calls if c[0] == "play"]

    def verbs(self) -> list[str]:
        return [v for v in self.backend.names() if v != "volume"]


def make_config(**behavior) -> Config:
    config = Config()
    if behavior:
        config = dataclasses.replace(config, behavior=dataclasses.replace(config.behavior, **behavior))
    return config
