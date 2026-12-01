# CLAUDE.md — Upright NFC Record Console Firmware

**Project:** Standalone NFC music player on Raspberry Pi, within an upright miniature faux-vinyl cabinet.  
**Primary platform:** Raspberry Pi Zero 2 W, Raspberry Pi OS Lite, Python 3.  
**Reference spec:** `HARDWARE_DESIGN.md` (read it first); also inspect `BLUEPRINT.svg` and `WIRING_DIAGRAM.svg` for the physical constraints.  
**Desired outcome:** Implement a reliable appliance, not a one-off demo script.

## 0. Instructions to the coding agent

You are the implementation engineer. **Start coding immediately from this specification**. Build small, testable modules with a simulation mode runnable on macOS/Windows/Linux without physical GPIO, then deploy to a Pi. Prefer a working offline MVP over complex optional features. Do not request a recipient name or unknown Spotify IDs before building: leave those values configurable and finish the software architecture first.

Do **not**:
- Fabricate NFC UIDs, Spotify track URIs, song audio files, successful hardware tests, or CAD measurements.
- Commit authentication secrets, copyrighted song files, or downloaded Spotify Soloist binaries.
- Bind Spotify Soloist's unauthenticated local control API to an external interface.
- Require the decorative tonearm to work for the initial MVP.
- Create a cloud dependency or a full React/Next.js UI. This is an embedded Linux service.
- Wire output speaker `-` terminals to ground: the I²S amplifier uses bridge-tied speaker outputs.

## 1. Approved product behavior

The cabinet contains a **stationary vertical 105 mm faux-vinyl record** on a 118 mm stationary platter. A PN532 NFC reader behind a thin nonmetallic window scans an NTAG213 sticker on each record. The user selects one of **14 unique singles** from the integrated shelf and mounts it using a center locating post and removable magnetic puck.

- **Default behavior:** A recognized, stable tag begins playback of its **one assigned track from the beginning**. No full-album autoplay and no autoplay of the next track.
- Same tag held in place must **never repeatedly restart** music on subsequent polls.
- When record is removed for a verified interval, **stop and clear selection** (configurable to pause).
- When another record replaces it, cancel the previous track and play the newly selected song exactly once.
- Unknown/unassigned tags do not play music. Status LED gives a distinct error indication; logs show a redacted/partial identifier if necessary.
- Volume is adjusted by a physical rotary encoder. Encoder short press = toggle pause/resume; long press >= 3s = request graceful OS shutdown. This is **not** an electrical power-off; owner uses the rear DC switch after shutdown.
- LED patterns should be simple, documented, and non-distracting: booting, ready, playback, paused, unknown tag/error, graceful shutdown.
- Network connection is not required for **local** audio playback. Spotify integration is opt-in and must fail gracefully without suppressing local mode.
- Decorative tonearm is not part of MVP behavior. If Hall sensor is later fitted, expose `tonearm_enabled=false` by default and a clearly documented gated playback policy.

## 2. Initial canonical song catalog: EXACTLY 14 UNIQUE RECORDS

Give each song a stable slug and integer order in SQLite. Do not silently deduplicate further or replace songs. The list below is intentional. Album data is OPTIONAL and should not be guessed.

| # | slug | Artist | Track title |
| ---: | --- | --- | --- |
| 1 | `mj-you-rock-my-world` | Michael Jackson | You Rock My World |
| 2 | `mj-beat-it` | Michael Jackson | Beat It |
| 3 | `mj-smooth-criminal` | Michael Jackson | Smooth Criminal |
| 4 | `mj-the-way-you-make-me-feel` | Michael Jackson | The Way You Make Me Feel |
| 5 | `mj-love-never-felt-so-good` | Michael Jackson | Love Never Felt So Good |
| 6 | `weeknd-as-you-are` | The Weeknd | As You Are |
| 7 | `styles-golden` | Harry Styles | Golden |
| 8 | `grande-no-tears-left-to-cry` | Ariana Grande | no tears left to cry |
| 9 | `ocean-pink-and-white` | Frank Ocean | Pink + White |
| 10 | `aiko-while-were-young` | Jhené Aiko | While We're Young |
| 11 | `onedirection-what-a-feeling` | One Direction | What a Feeling |
| 12 | `grande-everytime` | Ariana Grande | everytime |
| 13 | `styles-cherry` | Harry Styles | Cherry |
| 14 | `khalid-8teen` | Khalid | 8TEEN |

A companion `records.csv` contains the same canonical rows and blank fields for physical `tag_uid`, `local_file`, and `spotify_uri`. **Never invent these fields**. Provide a command to import/seed all 14 records, validate duplicates and register actual tags after acquisition.

## 3. Hardware contract and pin map

The board may be swapped to a Raspberry Pi 3 B+ for bench testing. Abstract the pin map and provide a documented optional override. The initial production target is Pi Zero 2 W.

| Device / signal | BCM | Physical |
| --- | ---: | ---: |
| PN532 SCLK (SPI0) | 11 | 23 |
| PN532 MOSI (SPI0) | 10 | 19 |
| PN532 MISO (SPI0) | 9 | 21 |
| PN532 select (software SPI CS) | 5 | 29 |
| PN532 3V3/GND | — | 1/6 |
| Stereo MAX98357A BCLK | 18 | 12 |
| Stereo MAX98357A LRCLK | 19 | 35 |
| Stereo MAX98357A DIN | 21 | 40 |
| Rotary encoder A/B | 22/23 | 15/16 |
| Encoder push | 27 | 13 |
| LED | 25 | 22 |
| Tonearm Hall (optional) | 17 | 11 |

- Configure PN532 for **SPI** and confirm exact switch settings for the purchased module.
- Use `adafruit-circuitpython-pn532` + `adafruit-blinka`; verify actual APIs against installed versions.
- Use `gpiozero` / libgpiod-compatible backend or equivalent supporting Pi OS, with software switch debounce.
- Digital audio uses **I²S**; document and configure Raspberry Pi OS-compatible audio overlay, ALSA/PipeWire routing as appropriate. Do not blindly copy outdated overlay or apt commands; inspect current Pi OS version and actual device list before committing a setup script.
- Amplifier obtains regulated **5 V through the fused low-voltage distribution** (not from arbitrary GPIO output), with common ground.
- Expose hardware-safety setup checks (temperature, low voltage where accessible, no shorted speaker leads).

## 4. Architecture / source layout

Build the following (refine file names if necessary, but keep responsibilities separate):

```text
nfc-record-console/
├── CLAUDE.md
├── HARDWARE_DESIGN.md
├── README.md
├── pyproject.toml
├── .env.example
├── .gitignore
├── records.csv
├── config.example.yaml
├── src/record_console/
│   ├── __init__.py
│   ├── app.py                # wiring / lifecycle / signal handlers
│   ├── config.py             # typed validated config
│   ├── models.py             # immutable event, record, selection/state models
│   ├── db.py                 # SQLite schema + repository
│   ├── nfc.py                # PN532 reader + FakeNFCReader
│   ├── detector.py           # stable UID, time-based detection/removal
│   ├── state_machine.py      # pure state transitions and actions
│   ├── controls.py           # encoder/button/Hall abstraction + simulation
│   ├── indicators.py         # LED state patterns + mock
│   ├── playback/
│   │   ├── base.py           # PlaybackBackend protocol
│   │   ├── local.py          # mpv backend
│   │   ├── soloist.py        # Spotify Soloist backend (opt-in)
│   │   └── fake.py           # deterministic test backend
│   ├── cli.py                # init-db, seed, enroll, list, test, diagnostics
│   └── telemetry.py          # structured logs, no secret disclosure
├── tests/
│   ├── test_detector.py
│   ├── test_state_machine.py
│   ├── test_db.py
│   ├── test_controls.py
│   ├── test_local_backend.py
│   └── test_e2e_simulation.py
├── scripts/
│   ├── install_pi.sh
│   ├── check_hardware.sh
│   ├── setup_audio.sh
│   └── run_simulation.sh
└── deployment/
    ├── record-console.service
    └── soloist.service.example
```

Code quality: type hints, concise docstrings, separated interfaces, robust cleanup, structured logging, idempotent setup scripts, strict no-secret-in-log rules, and deterministic unit tests. Prefer one process with a small worker/thread for NFC I/O and a serialized event loop for all state changes; avoid racing multiple playback commands.

### Suggested dependency philosophy

- Python 3, SQLite (`sqlite3` standard lib), `adafruit-circuitpython-pn532`, `adafruit-blinka`, `gpiozero`, PyYAML or TOML config, `pytest`.
- Local player: call `mpv` safely through an argument-vector `subprocess` or its JSON IPC socket; **never** use `shell=True` to compose song filenames.
- Soloist: direct WebSocket connection or `soloist ctl` wrapper, whichever is simpler and more testable. Use a **mock transport** in unit tests.
- Avoid heavy databases, message queues, Docker, GUI desktops, or API servers for MVP.

## 5. Data model / seeding

Implement migrations (e.g., `schema_version` and numbered SQL migration files) and at least:

```sql
CREATE TABLE records (
  id INTEGER PRIMARY KEY,
  slug TEXT UNIQUE NOT NULL,
  artist TEXT NOT NULL,
  title TEXT NOT NULL,
  tag_uid TEXT UNIQUE,
  preferred_backend TEXT NOT NULL DEFAULT 'local'
    CHECK (preferred_backend IN ('local','spotify')),
  local_file TEXT,
  spotify_uri TEXT,
  enabled INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_records_tag_uid
  ON records(tag_uid) WHERE tag_uid IS NOT NULL;
```

Implement safe update paths, `--dry-run` for imports, and repeated idempotent seeding (do not overwrite manually enrolled UIDs or saved URIs). Tag UIDs: normalize uppercase ASCII hexadecimal without separators, preserve leading zero bytes, never treat as integers. UID is a convenient physical lookup ID, **not a secure authentication credential**. Enroll with a `record-console enroll <slug>` CLI that waits for one *stable, new* tag, displays candidate UID, and confirms before write to DB. Reject duplicate tags and unknown song slugs.

Configured playback references may be absent initially; this is normal. Display `UNCONFIGURED_MEDIA` and never crash or play an arbitrary track.

## 6. Deterministic state machine / NFC timing

Use monotonic timestamps for detection and physical inputs, not wall-clock time. Suggested defaults, adjustable after actual tests:

```yaml
nfc:
  poll_interval_ms: 100
  stable_reads: 3
  removal_grace_ms: 650
  swap_grace_ms: 150
behavior:
  insert_action: play_from_start
  removal_action: stop
  same_tag_retrigger: false
  resume_after_pause_on_same_tag: only_with_button
  track_end_action: stay_selected_stopped
controls:
  long_press_shutdown_ms: 3000
  encoder_volume_step: 4
  min_volume: 0
  max_volume: 85
```

Algorithm must distinguish `EMPTY`, `CANDIDATE(uid)`, `SELECTED(uid, playing|paused|ended)`, `REMOVAL_PENDING(uid)`, and error/recovery state. Define explicit transition table and isolate side effects from transition logic:

- 3 stable polls of an incoming UID -> recognize once, find configured track, play it once.
- Same UID on subsequent polls -> no new playback command.
- UID briefly missing for <650 ms -> preserve selected state, do not restart.
- UID absent continuously for >=650 ms -> stop/clear selection.
- Different stable UID -> switch exactly once, cancel previous playback, then start next selection. Never crossfade two simultaneous tracks.
- End-of-track while disc remains -> remain selected and stopped; do not replay unless the record is removed/re-mounted or the user presses play. (Make the `play` button behavior explicit: from ended state, restart once.)
- Unknown tag -> no playback, distinct LED signal, log reason without exposing sensitive tokens.
- Reader disconnected -> warning state and periodic reconnect with backoff, no CPU spin.
- Startup with a disc already mounted -> detect after startup debounce and play once.
- Shutdown -> stop playback, release resources, flush DB/logs, invoke approved system poweroff command using carefully scoped sudoers/polkit/systemd; don't run whole service as root.

**Time-based removal** handles real-world intermittent antenna misses, including interference from a nearby magnet. Hardware validation is still mandatory; software should not hide fundamentally unreliable NFC positioning.

## 7. Playback contracts

Define `PlaybackBackend` with async or sync-consistent:

- `play_track(ref, from_start=True) -> result`
- `pause()`, `resume()`, `stop()`
- `set_volume(0..100)` and `get_status()`
- `close()`
- explicit typed errors and backoff/retry, no unbounded queues

### A. Local backend — implement first, **default for gifting**

Use user-supplied, legally obtained MP3/FLAC tracks in `/var/lib/record-console/music/` (or configurable media dir). Never add commercial audio to source control. Validate paths are within configured media root and files exist, reject directory traversal, safely launch `mpv` with no playlist append and no autoplay next track. Configure a correct I²S ALSA/PipeWire output. Save user volume in application config or SQLite in an atomic manner. A non-copyrighted short test tone/sample *created by the builder* is acceptable for test fixtures.

### B. Spotify Soloist backend — **optional feature, no fabricated IDs**

Spotify introduced its official headless Soloist in 2026. It runs on Raspberry Pi Linux and controls individual `spotify:track:...` URIs via a localhost WebSocket API or `soloist ctl`.

- Install Soloist separately from its official downloads; **do not bundle or redistribute the Soloist executable**.
- User must generate their own Soloist API key and pair their own Spotify account. Do not hard-code secrets. Initial pairing/account entitlements depend on Spotify's current requirements.
- Use documented localhost WS mode (e.g. `--ws 127.0.0.1:8765`) and route via audio output to I²S device; no LAN-exposed WS port.
- Example command payload is `{ "type": "command", "command": "play", "uri": "spotify:track:<REAL_ID>" }`. Verify transport and responses against latest official docs rather than making up protocol states.
- Disable context/track repeat; make sure an NFC **single** does not continue to next queued song. If this can't be guaranteed in current Soloist device mode, use documented single-track mode or a controlled end-of-track stop and record the limitation transparently. Do not claim Spotify is offline capable.
- If Spotify is unavailable/unpaired/network down/track region blocked, signal failure and keep local backend operational.
- **Build lifecycle:** Spotify Soloist binaries currently expire ~90 days after build. Implement version/date reporting, an update-required diagnostic, and docs for obtaining a fresh binary. Do not auto-download without explicit user setup and do not claim a Spotify-only gift is maintenance-free.
- Never proxy the Soloist WebSocket API to a browser or expose it outside localhost. The API itself has no client authentication.

Official documentation:
- https://developer.spotify.com/documentation/soloist
- https://developer.spotify.com/documentation/soloist/reference/command-line
- https://developer.spotify.com/documentation/soloist/reference/websocket-api
- https://developer.spotify.com/documentation/soloist/reference/downloads-and-updates

## 8. User-facing controls and status

**Encoder:** clockwise raises volume, counterclockwise lowers volume, bounds 0–85 (configured conservative default; map across actual backend 0–100). Short press toggles pause/resume only when a known configured tag remains. Long press >=3000ms triggers graceful shutdown once; don't also issue short-press on release. Debounce encoder chatter. Persist volume, but throttle writes to avoid SD-card wear.

**LED:** compact state table recommended: slow warm pulse on boot, steady dim when ready, gentle fade or steady brighter while playing, brief 2-pulse pause indicator, 3 quick flashes unknown/unconfigured tag, slow red (or distinct single-color blink if using simple LED) for hardware/backend error, rapid pulse during shutdown. Keep implementation consistent with hardware LED type; single-color LED cannot display red/green states.

**Tonearm:** decorative by default. Optional sensor input via GPIO17 and `tonearm_enabled` should be tested separately from base NFC player. Avoid changing auto-play behavior for owners without this upgrade.

## 9. Configuration example / filesystem

- `/etc/record-console/config.yaml` — system config (owner-readable where appropriate).
- `/var/lib/record-console/records.db` — database, durable writable location.
- `/var/lib/record-console/music/` — owner-supplied audio files (not in git).
- `~/.config/record-console/` — simulation/test config if convenient.
- `/etc/record-console/soloist.env` — root/protected systemd environment, mode 0600, for Soloist API key; never echo key to logs or commit it.
- `config.example.yaml` with safe defaults, no embedded secrets.

Use nonroot dedicated `recordconsole` account with only required groups/devices; add minimal permission to trigger orderly shutdown, not broad sudo.

## 10. Commands / deployment

Implement CLI commands (exact syntax can vary if documented):

```bash
record-console init-db
record-console seed --csv records.csv
record-console list
record-console enroll mj-beat-it
record-console validate-media
record-console diagnostics
record-console run --simulate
record-console run --hardware
pytest -q
```

Provide install steps in `README.md` and idempotent shell scripts:

1. Install Raspberry Pi OS Lite, create user, configure SSH/Wi‑Fi and update packages.
2. Enable SPI for PN532; verify Pi sees the reader.
3. Install packages/dependencies in Python virtualenv (OS-dependent versions handled appropriately).
4. Wire/test stereo I²S, verify audio device and `mpv` playback.
5. Run PN532 UID scan; test on real PVC disc with magnetic puck.
6. Create/enroll all 14 records; copy local songs or register valid Spotify URIs.
7. Install systemd service: `After=...` suitable dependencies, `Restart=on-failure`, mild `RestartSec`, proper shutdown timeout, no excessive process privileges.
8. Confirm cold boot starts service automatically, a disc already mounted plays once, and long-press shutdown is clean.
9. Add optional Soloist service only after local mode passes; document pairing, current version, and regular update procedure.

Development may be performed on a separate PC/macOS using simulation, then deployed using `rsync`/SSH or git, without requiring a display attached to the Pi.

## 11. Tests — mandatory before calling MVP complete

Use simulated NFC reader, fake clock, fake volume encoder, and fake player to run all automated tests on a non-Pi machine:

1. Seed creates 14 records exactly; re-seed does not overwrite assigned tag IDs.
2. Tag UID normalization preserves byte order/leading zeros and rejects collisions.
3. Three repeated reads trigger only one playback action.
4. Same UID for 1 hour (simulated) doesn't retrigger.
5. Missed scans shorter than grace do not stop/restart.
6. Removal past grace stops once and clears state.
7. Replacing record stops previous then plays new exactly once.
8. Unknown UID does not play.
9. Configured song with missing local file or absent Spotify URI does not crash.
10. Physical short vs long encoder press is disambiguated; volume bounds respected.
11. Backend throws/disconnects: no busy loop; meaningful recoverable error state.
12. Playback ending with disc present stays ended; button can restart intentionally.
13. Startup with tag already present works.
14. Simulate shutdown while playing: release reader/player and flush DB.
15. Input malformed config/CSV rejects safely.

**Hardware acceptance tests** (write a test log with observed timestamps; do not pretend to have run on physical Pi):

- 14 real tags individually scanned through actual PVC + thin NFC window + mounted magnetic puck; test each at 0/90/180/270 degrees. Target >=95% first-attempt detection within 1 s, and no spurious changes over a five-minute stationary test. If the puck/angle interferes, redesign mount rather than relaxing the requirement.
- Music stereo L/R verified, no speaker-to-ground wiring, no Pi undervoltage at normal maximum volume.
- All controls work when no record is present and while audio is playing.
- Power-cycle, clean shutdown, cable unplug stress, offline startup in local mode.
- 14 physical covers fit the shelf and can be removed without scraping.

## 12. Priority and phase definition

**Phase 1 — now / simulation:** scaffold project, models/SQLite migrations, seed 14 records, fake reader/player/controls, deterministic state machine and automated tests, `config.example.yaml`, CLI and README. This phase is independent of purchased hardware and real music files.

**Phase 2 — physical MVP:** PN532 SPI implementation, local `mpv` playback to I²S stereo amp, encoder and LED, stable auto-start via systemd, safe shutdown. Bench test hardware before final enclosure.

**Phase 3 — optional Spotify:** Spotify Soloist integration, pairing documentation, URI mapping interface, error handling and expiration/update instructions.

**Phase 4 — finish and polish:** calibration CLI, optional tonearm Hall sensor, report NFC reliability, capture actual 14 UID mappings, user-friendly setup/instructions, recoverable power/network errors. Web-based enrollment UI is an optional stretch goal only after CLI flows work.

**Immediately start Phase 1.** Return a short architecture summary, created files, commands to run tests/simulation, test results **actually executed**, and a concise list of remaining physical validation gates. If implementation is blocked by hardware, proceed with mocked interfaces rather than stopping work.
