# Behaviour reference

How the console decides what to do, in two layers: the **detector** turns noisy NFC
polls into clean events; the **state machine** turns events into playback actions.
Both are pure and clock-driven (`src/record_console/detector.py`,
`src/record_console/state_machine.py`); the engine executes their actions on one thread.

```
 PN532 ──poll 100 ms──▶ TagDetector ──RecordPlaced/Removed──▶ catalog lookup ──TagPlaced──┐
 EC11  ──edges────────▶ ButtonInterpreter / QuadratureDecoder ──Short/LongPress, Volume──┤
 mpv / Soloist ───────▶ TrackEnded / TrackFailed (mapped to play ids) ───────────────────┤
                                                                                          ▼
                                        StateMachine.transition(state, event) → (state', actions)
                                                                                          │
                     Play / Pause / Resume / Stop / SetVolume / ScheduleRetry / PowerOff ◀┘
                     LED pattern = led_pattern_for(state')   (never set directly)
```

## 1. Detector (physical presence)

| Phase | Meaning |
| --- | --- |
| `EMPTY` | nothing confirmed on the platter |
| `CANDIDATE(uid)` | read fewer than `stable_reads` times |
| `PRESENT(uid)` | confirmed; the last poll read it |
| `REMOVAL_PENDING(uid)` | confirmed, but recent polls missed it |
| `FAULT` | reader disconnected; timers frozen |

| From | Input | To | Emits |
| --- | --- | --- | --- |
| `EMPTY` | read `A` | `CANDIDATE(A, 1)` | — |
| `CANDIDATE(A, n)` | read `A`, `n+1 ≥ stable_reads` | `PRESENT(A)` | `RecordPlaced(A)` |
| `CANDIDATE(A, n)` | miss, `A` last read `< removal_grace` ago | unchanged (count kept) | — |
| `CANDIDATE(A, n)` | miss, `≥ removal_grace` | `EMPTY` | — |
| `CANDIDATE(A, n)` | read `B` | `CANDIDATE(B, 1)` | — |
| `PRESENT(A)` | read `A` | `PRESENT(A)` | — (never re-emitted) |
| `PRESENT(A)` | miss | `REMOVAL_PENDING(A)` | — |
| `REMOVAL_PENDING(A)` | read `A` | `PRESENT(A)` | — |
| `REMOVAL_PENDING(A)` | `A` unread for `≥ removal_grace` | `EMPTY` | `RecordRemoved(A)` |
| `PRESENT/PENDING(A)` | `B` confirmed **and** seen `≥ swap_grace` | `PRESENT(B)` | `RecordPlaced(B, replaced=A)` |
| `PRESENT(A)` | stray `B` read, then `A` again | `PRESENT(A)` | — (candidate discarded) |
| any | reader error ×3 | `FAULT` | `ReaderFault` (once) |
| `FAULT` | reader reopened | previous; `A` gets a fresh grace period | `ReaderRecovered` |

Defaults: `poll_interval_ms 100`, `stable_reads 3`, `removal_grace_ms 650`,
`swap_grace_ms 150`. Detection latency ≈ 200 ms plus read time. Removal latency ≈ 650–750 ms.

## 2. Console state machine (intent)

State = phase × selection (the mounted record) × parked selection (pause mode) × volume
× reader health × tonearm.

| State / status | Event | Next | Actions |
| --- | --- | --- | --- |
| `BOOTING` | `Booted` | `IDLE` | `SetVolume(saved)` |
| `IDLE` | `TagPlaced` playable | `SELECTED · playing` | `PlayTrack(id)` |
| `IDLE` | `TagPlaced` unknown / disabled | `SELECTED · unknown_tag` | — |
| `IDLE` | `TagPlaced` no media / missing file / backend off | `SELECTED · unconfigured` | — |
| `SELECTED(A)` | `TagPlaced(A)` | unchanged | — (**never restarts**) |
| `SELECTED(A) · playing/paused` | `TagPlaced(B)` | `SELECTED(B) · …` | `Stop`, then `PlayTrack` (never two at once) |
| `SELECTED · playing/paused` | `RecordRemoved` (stop mode) | `IDLE` | `Stop` |
| `SELECTED · playing` | `RecordRemoved` (pause mode) | `IDLE`, parked = paused | `Pause` |
| `IDLE`, parked `A` | `TagPlaced(A)` | `SELECTED · paused` | — (knob resumes; `auto` policy resumes; `same_tag_retrigger` restarts) |
| `SELECTED · playing` | `ShortPress` | `paused` | `Pause` |
| `SELECTED · paused` | `ShortPress` | `playing` | `Resume` |
| `SELECTED · ended` / `failed` | `ShortPress` | `playing` | `PlayTrack(new id)` — restart once, from the start |
| `IDLE` / unknown / unconfigured | `ShortPress` | unchanged | — |
| any | `HoldFeedback(on/off)` | LED overlay only | — |
| any | `LongPress` | `SHUTTING_DOWN` | `Stop`, `PowerOff` (once) |
| any | `SIGTERM` | `SHUTTING_DOWN` | `Stop`, exit (no power-off) |
| any | `VolumeTurned(n)` | volume ± n·step, clamped 0–85 | `SetVolume` (saved 5 s after the knob rests) |
| `· playing/paused` with id | `PlaybackEnded(id)` | `ended` | — (**stays selected and quiet**) |
| any | `PlaybackEnded(other id)` | unchanged | — (stale event from a replaced track) |
| `· playing` | `PlaybackFailed(retryable)` | `failed` | `ScheduleRetry` after 1 s, 3 s, 8 s — then give up |
| `· failed` | `RetryPlayback(id)` | `playing` | `PlayTrack(new id)` |
| `· paused` | `PlaybackFailed` | `failed` | — (a paused song never restarts by itself) |
| any | `ReaderFault` / `ReaderRecovered` | reader health flag | — (music keeps playing) |
| `SHUTTING_DOWN` | anything | unchanged | — |

### Optional tonearm gate (`tonearm.enabled: false` by default)

Lowering the arm onto the record plays (or resumes); lifting it pauses. A record placed
while the arm is up is *cued* and waits. Owners without the Hall sensor see no change.

## 3. LED

| Pattern | When | Look |
| --- | --- | --- |
| booting | service starting | slow warm breathing (3 s) |
| ready | no record, or song finished | steady dim glow |
| playing | music playing | steady, brighter glow |
| paused | paused | two soft pulses, then a slow shallow breath |
| attention | unknown or not-set-up record | three quick flashes every 3 s |
| fault | reader offline or playback failed | hard 1 s on / 1 s off blink |
| hold | knob held ≥ 1 s | glow rises toward the 3 s power-off point |
| shutdown | powering off | rapid pulse, then off |

Patterns crossfade over 280 ms, are gamma-corrected, capped at `led.max_brightness`,
and a steady pattern costs zero CPU. Priority: shutdown › hold › booting › fault › selection.

## 4. Requirement traceability (CLAUDE.md §11)

| # | Requirement | Test |
| --- | --- | --- |
| 1 | Seed creates 14; re-seed keeps tags | `test_db.py::test_seed_creates_exactly_the_14_canonical_records`, `…reseed_is_idempotent…` |
| 2 | UID normalization, collisions | `test_db.py::test_uid_normalization*`, `…duplicate_tags_are_rejected` |
| 3 | 3 reads → one play | `test_e2e_simulation.py::test_three_stable_reads_trigger_exactly_one_play` |
| 4 | Same UID 1 h → no retrigger | `…::test_same_record_for_an_hour_never_retriggers` |
| 5 | Short misses → no stop/restart | `…::test_missed_reads_shorter_than_grace_do_not_stop_or_restart` |
| 6 | Removal → stop once, clear | `…::test_removal_past_grace_stops_once_and_clears` |
| 7 | Replace → stop then play once | `…::test_replacing_a_record_stops_previous_then_plays_new_exactly_once` |
| 8 | Unknown UID never plays | `…::test_unknown_tag_does_not_play` |
| 9 | Missing file / no URI → no crash | `…::test_missing_file_or_absent_spotify_uri_never_crashes` |
| 10 | Short vs long press; volume bounds | `…::test_short_and_long_press_are_disambiguated`, `test_controls.py` |
| 11 | Backend outage → no busy loop | `…::test_backend_outage_retries_with_backoff…`, `…player_crash…`, `…reader_unplugged…` |
| 12 | End with disc present stays ended | `…::test_track_end_stays_ended_and_button_replays_once` |
| 13 | Startup with tag present | `…::test_startup_with_a_record_already_mounted_plays_once` |
| 14 | Shutdown while playing releases & flushes | `…::test_shutdown_while_playing_releases_everything_and_flushes` |
| 15 | Malformed config/CSV rejected | `test_config_and_catalog.py` |
