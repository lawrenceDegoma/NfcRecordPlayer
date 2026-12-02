# NFC Record Console

Firmware for a small walnut-and-black cabinet with an upright faux-vinyl platter.
Choose one of fourteen records from the shelf, put it on the platter, and its song
plays. There's no screen and no phone: just a knob and one warm status light.

It runs as a single quiet Python service on a Raspberry Pi Zero 2 W. Local music files
are the default, so it plays offline indefinitely. Spotify is optional.

```
╭────────────────────────────────────────────╮
│  NFC Record Console                        │
│  guided tour · about 30 seconds            │
╰────────────────────────────────────────────╯
  — Mount record 02 from the shelf — three stable reads, then it plays once
    1.49s  ▶ Playing          02 · Michael Jackson — Beat It  LED ● warm glow
  — The antenna misses a few reads (< 650 ms): nothing restarts
  — Quick swap to record 07: the old song stops, the new one starts exactly once
    7.39s  ▶ Playing          07 · Harry Styles — Golden  LED ● warm glow
  — The song finishes with the record still mounted: it stays selected and quiet
    8.57s  ■ Finished         07 · Harry Styles — Golden · press the knob to play again
```

## Try it on a laptop (no hardware needed)

```bash
./scripts/run_simulation.sh          # narrated demo of every behaviour
./scripts/run_simulation.sh -i       # place records, turn the knob, unplug the reader…
./scripts/run_simulation.sh --test   # the automated test suite
```

The simulator runs the real engine, detector and state machine with a fake reader,
knob and player. It uses the same timing as the real hardware.

## How it behaves

| You… | The console… |
| --- | --- |
| put a record on | plays its one song from the start after 3 stable reads (~0.2 s) |
| leave it there | never restarts it, even for hours, even if the antenna drops out briefly |
| swap records | stops the old song, then starts the new one exactly once |
| take it off | stops after it has been gone 650 ms (configurable to pause) |
| let the song end | stays quiet with the record selected; a press plays it again |
| use a record that isn't set up | stays silent and flashes the light three times |
| turn the knob | changes volume between 0 and 85, with or without a record |
| press the knob | pauses or resumes, or replays a finished song |
| hold the knob 3 s | stops cleanly and powers the Pi down; then use the rear switch |

The full transition tables, LED patterns and requirement-to-test traceability are in
[docs/STATE_MACHINE.md](docs/STATE_MACHINE.md). A friendly one-page guide for the
person receiving the console is in [docs/OWNER_GUIDE.md](docs/OWNER_GUIDE.md).

## Architecture

One process. Each piece does one job, and every piece except the hardware drivers runs
without hardware.

```
src/record_console/
├── models.py          immutable records, events, state; UID normalisation
├── config.py          typed YAML config; unknown keys and bad values rejected
├── catalog.py         records.csv parsing; all-or-nothing validation
├── db.py              SQLite (WAL, numbered migrations), idempotent seeding
├── detector.py        pure: noisy NFC polls → RecordPlaced / RecordRemoved
├── state_machine.py   pure: (state, event) → (state', actions); LED = f(state)
├── controls.py        pure quadrature decoder + debounced button; gpiozero adapter
├── indicators.py      LED patterns as functions of time; crossfading animator
├── nfc.py             PN532 over SPI, fake reader, polling worker with backoff
├── engine.py          the single serialized event loop that executes actions
├── playback/          local mpv (default) · Spotify Soloist (opt-in) · fake
├── app.py             wiring, startup order, signals, clean shutdown
├── cli.py             record-console command line
├── diagnostics.py     power, thermal, SPI, audio, database, polkit, Spotify checks
├── simulator.py       interactive and demo simulator
└── telemetry.py       structured logs with secret redaction; systemd notify/watchdog
```

Design rules:
* **The logic never touches I/O.** The detector and the state machine are pure
  functions of a monotonic clock, so all timing behaviour is tested deterministically.
* **One thread changes state.** The NFC worker, GPIO callbacks, players and signals
  only *post* events to a bounded queue.
* **Nothing spins.** Reader and player outages retry with exponential backoff. A
  systemd watchdog restarts a wedged loop.
* **Nothing unsafe reaches a shell.**
  * mpv is launched from an argument vector.
  * File names travel over its JSON socket.
  * Every path is resolved and must stay inside the media folder.

## Building it

The cabinet, wiring and fabrication gates are in
[docs/HARDWARE_DESIGN.md](docs/HARDWARE_DESIGN.md),
[docs/BLUEPRINT.svg](docs/BLUEPRINT.svg) and
[docs/WIRING_DIAGRAM.svg](docs/WIRING_DIAGRAM.svg). The pin map (BCM) defaults to:

| Signal | GPIO | Pin | | Signal | GPIO | Pin |
| --- | ---: | ---: | --- | --- | ---: | ---: |
| PN532 SCLK / MOSI / MISO | 11 / 10 / 9 | 23 / 19 / 21 | | Encoder A / B | 22 / 23 | 15 / 16 |
| PN532 chip select | 5 | 29 | | Encoder push | 27 | 13 |
| I²S BCLK / LRCLK / DIN | 18 / 19 / 21 | 12 / 35 / 40 | | Status LED | 25 | 22 |
| Tonearm Hall (optional) | 17 | 11 | | | | |

To change a pin, override it under `hardware.pins` in the config. The config rejects
collisions with SPI, I²S or the ID EEPROM. A Pi 3 B+ works for bench testing with the
same header.

> ⚠ The amplifier's speaker outputs are bridge-tied. **Never connect a speaker −
> terminal to ground.** Power the amplifier from its own fused 5 V branch, not a GPIO pin.

## Installing on the Pi

Use a fresh **Raspberry Pi OS Lite** (Bookworm or newer, 64-bit). Set up SSH and
Wi-Fi in Raspberry Pi Imager, then:

```bash
sudo apt update && sudo apt full-upgrade -y
git clone <this repository> ~/NfcRecordPlayer   # or: rsync -a ./ pi@recordconsole.local:NfcRecordPlayer/
cd ~/NfcRecordPlayer
```

1. **Install the app.** Run `sudo ./scripts/install_pi.sh`. This step:
   * installs mpv, lgpio and polkit
   * enables SPI
   * creates the unprivileged `recordconsole` account
   * installs into `/opt/record-console/venv`, plus a `record-console` command that
     always runs as that account with the system config
   * creates `/etc/record-console/config.yaml` (it never overwrites an existing one)
   * seeds the 14 records
   * installs the polkit rule that allows *only* power-off
   * enables the systemd service

   It's safe to re-run, for example after `git pull`.
2. **Set up audio.** Run `sudo ./scripts/setup_audio.sh`, reboot, then run it again.
   * The first run inspects your OS, config.txt location and the overlays it actually
     has, then adds a marked `dtoverlay` block (with a backup).
   * The second run finds the I²S card in `aplay -l` and writes a shared ALSA device
     `recordconsole`.
   * It also enables an optional silent keep-alive that stops the amplifier popping.
   * It finishes by playing a chime on the left speaker, then the right.
3. **Check everything.** Run `./scripts/check_hardware.sh`, adding `--probe-nfc` to talk to the reader. It prints the manual multimeter checks too.
4. **Add music.** Copy your own legally obtained MP3/FLAC files into
   `/var/lib/record-console/music/` (the installer gives your user write access), then:
   ```bash
   record-console set-media mj-beat-it --file "Michael Jackson/Beat It.flac"
   record-console validate-media
   ```
5. **Enroll the tags.** Stop the service first; enrollment uses the reader:
   ```bash
   sudo systemctl stop record-console
   record-console enroll --all
   sudo systemctl start record-console
   ```
   Enrollment walks through every record without a tag. For each one, place the
   record, check the UID it shows, confirm, then take it off. A tag that already
   belongs to another record is refused. Already know a UID, for example from a phone
   NFC app? Use `record-console assign <slug> 04:A2:…`.
6. **Back up the mapping.** Run `record-console export --csv records-backup.csv` and keep it somewhere safe.
7. **Run the acceptance gates.** Work through [docs/HARDWARE_TESTS.md](docs/HARDWARE_TESTS.md) on the real hardware.

On the Pi, `record-console` always runs as the `recordconsole` account, through
`sudo`, with `/etc/record-console/config.yaml`. That account owns the database and
the reader, GPIO and audio devices.

## Command line

| Command | What it does |
| --- | --- |
| `record-console init-db` | create or migrate the database |
| `record-console seed --csv records.csv [--dry-run]` | import the catalog; never overwrites enrolled tags or media |
| `record-console list [--uids] [--json]` | records, tags (redacted by default) and music status |
| `record-console enroll <slug> \| --all` | register tags by placing records on the reader |
| `record-console assign <slug> <uid>` / `unassign <slug>` | manual tag management |
| `record-console set-media <slug> --file … \| --spotify-uri … [--backend …]` | what a record plays |
| `record-console validate-media` | every file exists, is readable and is inside the media folder |
| `record-console scan` | live view of tags being placed |
| `record-console nfc-test [slug…] [--angles …] [--soak S] [--empty S \| --empty-only]` | guided reliability test: detect time per angle, stationary stability, shelf check; saves a Markdown report |
| `record-console diagnostics [--probe-nfc]` | power, temperature, SPI, GPIO, audio, database, power-off permission, Spotify |
| `record-console speaker-test` | generated chime: left channel, then right |
| `record-console led-demo` | cycle through every LED pattern |
| `record-console export [--csv FILE]` | back up the catalog with full UIDs |
| `record-console run --hardware \| --simulate [--demo]` | run the console |

## Configuration

Every setting, its default and its purpose is in
[config.example.yaml](config.example.yaml). The ones you're most likely to change:

| Key | Default | |
| --- | --- | --- |
| `behavior.removal_action` | `stop` | `pause` keeps your place when a record is lifted |
| `controls.max_volume` | `85` | conservative ceiling for the 3 W amplifier |
| `controls.encoder_reverse` | `false` | flip if clockwise turns the volume down |
| `nfc.removal_grace_ms` | `650` | tune only after Gate A measurements |
| `led.max_brightness` | `0.6` | the light is a cue, not a lamp |
| `playback.local.audio_device` | `auto` | `alsa/recordconsole` after `setup_audio.sh` |

## Troubleshooting

| Symptom | Look at |
| --- | --- |
| Light blinks on/off steadily | `journalctl -u record-console -n 50`, then `record-console diagnostics` |
| A record flashes three times | `record-console list`: tag not enrolled, or music missing/unconfigured |
| No sound | `aplay -l`; run `sudo ./scripts/setup_audio.sh` again; check `audio_device` |
| Clicks at start/stop | anti-pop keep-alive: `systemctl status record-console-audio-keepalive` |
| Long press does nothing | `diagnostics` → Shutdown should say polkit allows power-off |
| Volume goes the wrong way | `controls.encoder_reverse: true` |
| Pi reboots at high volume | under-voltage: check `diagnostics` → Power and the 5 V wiring |

Logs go to journald with tag UIDs partially masked. Secrets are never logged.

## Development

```bash
uv venv --python 3.11 .venv && uv pip install --python .venv -e '.[dev]'
.venv/bin/python -m pytest -q        # all tests; integration tests run if mpv is installed
uvx ruff check src tests && uvx ruff format --check src tests
```

The test suite uses simulated time: an hour of polling runs in under a second.
`tests/support.py` has a `Rig` that drives the whole console tick by tick. Simulation
tag UIDs start with `F0`, so they can never collide with real NXP tags, which start
with `04`.

## Safety and privacy rules this code keeps

* No music, Spotify binaries, API keys or real tag UIDs in the repository.
* The service runs as `recordconsole` with no capabilities, under a read-only system
  sandbox. Power-off is the only privileged action, granted by one polkit rule.
* The Spotify Soloist WebSocket has no authentication, so it's bound to loopback only.
  The config refuses anything else.
* Tag UIDs are lookup IDs, not security credentials.

## Status

**Phase 1 (simulation)** is complete and tested.

**Phases 2 and 3** (PN532, mpv over I²S, GPIO, systemd, Soloist) are implemented
against the documented library and protocol APIs but **haven't run on real hardware
yet**. The gates in [docs/HARDWARE_TESTS.md](docs/HARDWARE_TESTS.md) decide when the
console is ready to wrap.
