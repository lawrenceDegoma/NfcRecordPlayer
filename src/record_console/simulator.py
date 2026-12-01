"""Laptop simulator: the real engine, detector and state machine with fake hardware.

``record-console run --simulate`` opens an interactive console where you place records,
turn and press the knob, unplug the reader and so on, and watch exactly what the
appliance would do. ``--demo`` plays a narrated tour of every behaviour.

Simulation tag UIDs start with ``F0``; real NTAG213 UIDs start with the NXP
manufacturer byte ``04``, so the two can never be confused.
"""

from __future__ import annotations

import shlex
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TextIO

from .app import Console, build_console
from .catalog import parse_catalog_file
from .config import Config
from .db import Repository
from .models import Booted, ConsoleState, Event, HoldFeedback, Phase, Record, SelectionStatus, redact_uid
from .state_machine import LedPattern, led_pattern_for
from .term import Style, banner, display_width, pad, section

SIM_UNKNOWN_UID = "F0DEADBEEF0000"

LED_GLYPHS: dict[LedPattern, tuple[str, str]] = {
    LedPattern.BOOTING: ("◌", "breathing"),
    LedPattern.READY: ("○", "dim glow"),
    LedPattern.PLAYING: ("●", "warm glow"),
    LedPattern.PAUSED: ("◐", "soft pulse"),
    LedPattern.ATTENTION: ("✳", "triple flash"),
    LedPattern.FAULT: ("◍", "slow blink"),
    LedPattern.HOLD: ("◉", "rising"),
    LedPattern.SHUTDOWN: ("◎", "rapid pulse"),
    LedPattern.OFF: (" ", "off"),
}


def sim_uid(number: int) -> str:
    return f"F0{number:012X}"


def build_sim_repository(csv_path: Path) -> Repository:
    """In-memory catalog seeded from ``records.csv`` with simulation-only UIDs."""
    repo = Repository.open(":memory:")
    repo.seed(parse_catalog_file(csv_path))
    for record in repo.list_records():
        repo.assign_tag(record.slug, sim_uid(record.number))
        if record.media_ref() is None:
            repo.set_media(record.slug, local_file=f"{record.slug}.flac")
    return repo


# --------------------------------------------------------------------------- printing


@dataclass
class Timeline:
    """Prints one tidy line per meaningful state change."""

    style: Style
    out: TextIO = field(default_factory=lambda: sys.stdout)
    started: float = field(default_factory=time.monotonic)
    max_volume: int = 85
    _last: ConsoleState | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def stamp(self) -> str:
        return self.style.muted(f"{time.monotonic() - self.started:6.2f}s")

    def say(self, text: str) -> None:
        with self._lock:
            print(text, file=self.out, flush=True)

    def narrate(self, text: str) -> None:
        self.say("\n  " + self.style(f"— {text}", "italic", "grey"))

    def on_change(self, state: ConsoleState, event: Event) -> None:
        last, self._last = self._last, state
        if last is not None and _same_except_volume(last, state) and last.volume != state.volume:
            self._volume_line(state.volume)
            return
        if isinstance(event, HoldFeedback) and event.active:
            self._line("◉", "Holding", "keep holding to power off · release to cancel", "amber")
            return
        icon, word, detail, color = describe(state)
        self._line(icon, word, detail, color, led=led_pattern_for(state))

    def _line(self, icon: str, word: str, detail: str, color: str, led: LedPattern | None = None) -> None:
        s = self.style
        led_part = ""
        if led is not None:
            glyph, desc = LED_GLYPHS[led]
            led_part = s(f"  LED {glyph} {desc}", "amber" if led is not LedPattern.FAULT else "red")
        self.say(f"  {self.stamp()}  {s(icon, color)} {pad(s(word, color, 'bold'), 16)} {detail}{led_part}")

    def _volume_line(self, volume: int) -> None:
        s = self.style
        filled = round(16 * volume / 100)
        ceiling = round(16 * self.max_volume / 100)
        bar = s("▰" * filled, "amber") + s("▱" * (ceiling - filled), "grey") + s("·" * (16 - ceiling), "grey")
        self.say(f"  {self.stamp()}  {s('◢', 'amber')} {pad(s('Volume', 'amber', 'bold'), 16)} {volume:>3}  {bar}")


def _same_except_volume(a: ConsoleState, b: ConsoleState) -> bool:
    return replace(a, volume=0) == replace(b, volume=0)


def describe(state: ConsoleState) -> tuple[str, str, str, str]:
    """(icon, headline, detail, colour) for a console state."""
    if state.phase is Phase.SHUTTING_DOWN:
        return "⏻", "Shutting down", "stopping playback, saving state", "amber"
    sel = state.selection
    reader = "" if state.reader_ok else "  (NFC reader offline — reconnecting)"
    if sel is None:
        if state.phase is Phase.BOOTING:
            return "◌", "Booting", "starting audio and the NFC reader", "grey"
        if not state.reader_ok:
            return "⚠", "Reader fault", "NFC reader offline — retrying with backoff", "red"
        parked = f"  (kept paused: {state.parked.describe})" if state.parked else ""
        return "○", "Ready", f"place a record{parked}", "grey"
    label = sel.describe
    match sel.status:
        case SelectionStatus.PLAYING:
            return "▶", "Playing", label + reader, "green"
        case SelectionStatus.PAUSED:
            return "‖", "Paused", label + reader, "yellow"
        case SelectionStatus.ENDED:
            return "■", "Finished", f"{label} · press the knob to play again" + reader, "cyan"
        case SelectionStatus.CUED:
            return "◌", "Cued", f"{label} · lower the tonearm to play", "cyan"
        case SelectionStatus.UNKNOWN_TAG:
            return "✳", "Unknown record", f"tag {redact_uid(sel.uid)} isn't in the catalog", "amber"
        case SelectionStatus.UNCONFIGURED:
            problem = sel.problem.value if sel.problem else "UNCONFIGURED_MEDIA"
            return "✳", "Not set up", f"{label} · {problem}", "amber"
        case SelectionStatus.FAILED:
            return "⚠", "Playback error", f"{label} · {sel.detail}", "red"
    return "?", str(sel.status), label, "grey"  # pragma: no cover


# --------------------------------------------------------------------------- driver


class Simulator:
    HELP = [
        ("place <n|slug>", "mount a record from the shelf"),
        ("remove", "take the record off"),
        ("swap <n>", "quick swap to another record"),
        ("lift", "lift and re-seat the same record (< grace)"),
        ("glitch", "antenna misses a few reads"),
        ("unknown", "mount a record with an unregistered tag"),
        ("+ / - / turn <±n>", "turn the volume knob"),
        ("press", "short press: pause / resume / replay"),
        ("hold", "hold the knob 3 s: graceful power-off"),
        ("end", "the song reaches its end"),
        ("crash", "the audio player dies mid-song"),
        ("unplug / replug", "disconnect / reconnect the NFC reader"),
        ("shelf", "list the records"),
        ("quit", "leave the simulator"),
    ]

    def __init__(self, config: Config, csv_path: Path, *, style: Style, out: TextIO | None = None):
        self.style = style
        self.out = out or sys.stdout
        self.repo = build_sim_repository(csv_path)
        self.records = self.repo.list_records()
        self.timeline = Timeline(style, self.out, max_volume=config.controls.max_volume)
        self.console: Console = build_console(
            config,
            simulate=True,
            repo=self.repo,
            player="fake",
            check_files=False,
            on_change=self.timeline.on_change,
        )
        self.console.poweroff = self._fake_poweroff
        self._thread: threading.Thread | None = None
        self.exit_code = 0

    # ----------------------------------------------------------------- lifecycle

    def start(self) -> None:
        self.timeline.on_change(self.console.engine.state, Booted())
        self.console.start()
        self._thread = threading.Thread(target=self._run_engine, name="engine", daemon=True)
        self._thread.start()

    def _run_engine(self) -> None:
        reason = self.console.engine.run(self.console._stop)
        self.console.close()
        if reason == "poweroff":
            self.console.poweroff(self.console.config.shutdown.command)

    def stop(self) -> None:
        if self._thread and self._thread.is_alive():
            self.console.request_stop(reason="simulator quit")
            self._thread.join(timeout=5)

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _fake_poweroff(self, command: tuple[str, ...]) -> bool:
        self.timeline.say(
            f"  {self.timeline.stamp()}  {self.style('⏻', 'amber')} "
            f"{self.style('Power-off', 'amber', 'bold')}        (simulation) would now run: {' '.join(command)}"
        )
        return True

    # ----------------------------------------------------------------- commands

    def find(self, token: str) -> Record | None:
        if token.isdigit():
            return next((r for r in self.records if r.number == int(token)), None)
        return next((r for r in self.records if r.slug == token or r.slug.startswith(token)), None)

    def execute(self, line: str) -> bool:
        """Run one command. Returns False when the user wants to quit."""
        try:
            parts = shlex.split(line)
        except ValueError:
            parts = line.split()
        if not parts:
            return True
        cmd, args = parts[0].lower(), parts[1:]
        reader = self.console.fake_reader
        controls = self.console.fake_controls
        backend = self.console.fake_backend
        assert reader and controls and backend
        if cmd in ("quit", "exit", "q"):
            return False
        if cmd in ("help", "?", "h"):
            self.print_help()
        elif cmd in ("shelf", "list", "ls"):
            self.print_shelf()
        elif cmd in ("place", "p", "mount", "swap", "s"):
            record = self.find(args[0]) if args else None
            if record is None:
                self.timeline.say(self.style("  which record? e.g. `place 2` or `place mj-beat-it`", "grey"))
            elif cmd in ("swap", "s"):
                reader.remove()
                time.sleep(0.25)  # faster than the 650 ms removal grace
                reader.place(sim_uid(record.number))
            else:
                reader.place(sim_uid(record.number))
        elif cmd in ("remove", "r", "off"):
            reader.remove()
        elif cmd == "lift":
            uid = reader.present
            reader.remove()
            time.sleep(0.35)
            if uid:
                reader.place(uid)
        elif cmd == "glitch":
            reader.dropouts = 3
        elif cmd == "unknown":
            reader.place(SIM_UNKNOWN_UID)
        elif cmd in ("turn", "t", "vol"):
            controls.turn(int(args[0]) if args else 1)
        elif set(cmd) == {"+"}:
            controls.turn(len(cmd))
        elif set(cmd) == {"-"}:
            controls.turn(-len(cmd))
        elif cmd in ("press", "b", "button"):
            controls.button(True)
            time.sleep(0.12)
            controls.button(False)
        elif cmd == "hold":
            controls.button(True)
            time.sleep(3.3)
            controls.button(False)
        elif cmd == "end":
            backend.finish()
        elif cmd == "crash":
            backend.crash()
        elif cmd == "unplug":
            reader.broken = True
        elif cmd == "replug":
            reader.broken = False
        else:
            self.timeline.say(self.style(f"  unknown command {cmd!r} — type `help`", "grey"))
        return True

    # ----------------------------------------------------------------- output

    def print_intro(self) -> None:
        s = self.style
        print(banner("NFC Record Console", "simulator · no hardware needed", style=s), file=self.out)
        self.print_shelf()
        print(section("Controls", style=s), file=self.out)
        self.print_help(compact=True)
        print(file=self.out)

    def print_shelf(self) -> None:
        s = self.style
        print(section("On the shelf", style=s), file=self.out)
        half = (len(self.records) + 1) // 2
        left, right = self.records[:half], self.records[half:]

        def cell(rec: Record) -> str:
            return f"{s(f'{rec.number:02d}', 'amber')}  {rec.artist} {s('—', 'grey')} {rec.title}"

        column = max((display_width(cell(r)) for r in left), default=0) + 4
        for i in range(half):
            line = pad(cell(left[i]), column)
            if i < len(right):
                line += cell(right[i])
            print(("  " + line).rstrip(), file=self.out)

    def print_help(self, compact: bool = False) -> None:
        s = self.style
        if compact:
            items = [s(cmd.split(" ")[0], "cream") for cmd, _ in self.HELP]
            print("  " + s(" · ", "grey").join(items) + s("   (help for details)", "grey"), file=self.out)
            return
        width = max(display_width(c) for c, _ in self.HELP)
        for cmd, desc in self.HELP:
            print(f"  {pad(s(cmd, 'cream'), width)}  {s(desc, 'grey')}", file=self.out)


def run_interactive(sim: Simulator, prompt: Callable[[str], str] = input) -> int:
    sim.print_intro()
    sim.start()
    try:
        while sim.running:
            try:
                line = prompt("")
            except EOFError:
                break
            if not sim.execute(line):
                break
            time.sleep(0.05)
    except KeyboardInterrupt:
        pass
    finally:
        sim.stop()
    return 0


DEMO_SCRIPT: list[tuple[str, str, float]] = [
    ("Power on: the LED breathes while booting, then settles to a dim glow", "", 1.2),
    ("Mount record 02 from the shelf — three stable reads, then it plays once", "place 2", 1.4),
    ("The antenna misses a few reads (< 650 ms): nothing restarts", "glitch", 1.2),
    ("Turn the knob clockwise three clicks", "turn 3", 0.8),
    ("Short press pauses…", "press", 1.0),
    ("…and another short press resumes", "press", 1.0),
    ("Quick swap to record 07: the old song stops, the new one starts exactly once", "swap 7", 1.4),
    ("The song finishes with the record still mounted: it stays selected and quiet", "end", 1.0),
    ("A press replays it from the start", "press", 1.0),
    ("Lift the record off (> 650 ms): playback stops and the selection clears", "remove", 1.4),
    ("Mount a record whose tag was never enrolled: no music, LED triple-flashes", "unknown", 1.4),
    ("Take it off again", "remove", 1.4),
    ("Mount record 14", "place 14", 1.2),
    ("The NFC reader is unplugged mid-song: fault blink, reconnect with backoff, music keeps playing", "unplug", 1.5),
    ("…and plugged back in: the record is still there, so nothing restarts", "replug", 2.2),
    ("Hold the knob for 3 seconds to power off gracefully", "hold", 1.5),
]


def run_demo(sim: Simulator) -> int:
    s = sim.style
    print(banner("NFC Record Console", "guided tour · about 30 seconds", style=s), file=sim.out)
    narration, _, pause = DEMO_SCRIPT[0]
    sim.timeline.narrate(narration)
    sim.start()
    time.sleep(pause)
    try:
        for narration, command, pause in DEMO_SCRIPT[1:]:
            if not sim.running:
                break
            if narration:
                sim.timeline.narrate(narration)
            if command:
                sim.execute(command)
            time.sleep(pause)
    finally:
        sim.stop()
    print(file=sim.out)
    return 0
