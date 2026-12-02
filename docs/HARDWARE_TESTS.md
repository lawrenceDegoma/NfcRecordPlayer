# Hardware acceptance log

Fill this in **on the real hardware**, with the date and what you actually observed.
Leave a row blank until it has been tested — a blank is honest, a guess is not.
Software tests (`pytest -q`) cover behaviour; this page covers the physical gates in
HARDWARE_DESIGN.md §9 and CLAUDE.md §11.

Build under test: `record-console version` → ________ · Pi OS: ________ · Date: ________

## Gate A — Tags through the real stack-up

Setup: PVC disc + 25 mm NTAG213 at ~16 mm radius + 1.5–2 mm printed window + puck fitted.
Target: ≥ 95 % first-attempt detection within 1 s; no spurious changes over 5 min.

Measure it with the guided test (service stopped first: `sudo systemctl stop record-console`):

```bash
record-console nfc-test                 # every enrolled record: 0/90/180/270° + 5 min stationary each (~85 min)
record-console nfc-test 3 7 --soak 0    # spot-check two records, angles only
record-console nfc-test --empty-only    # shelf false-start check: empty platter, 5 min
```

Mark 0° with a pencil tick on the platter and turn the disc a quarter at a time. The
command prompts for each mount and saves a report next to the database
(`/var/lib/record-console/reports/`, or `--report FILE`). The report includes this
table, already filled in with redacted UIDs, and every measurement behind it. Detect
time runs from the reader's first read of the tag to confirmation, so mounting speed
doesn't count. Ctrl-C stops the run and still saves what was measured. The exit code
is 0 only if the targets are met. The targets are fixed: if the hardware misses them,
change the mount, not the numbers.

| # | Slug | Tag UID (redacted) | 0° | 90° | 180° | 270° | 5-min stationary: changes? | Notes |
| ---: | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | mj-you-rock-my-world | | | | | | | |
| 2 | mj-beat-it | | | | | | | |
| 3 | mj-smooth-criminal | | | | | | | |
| 4 | mj-the-way-you-make-me-feel | | | | | | | |
| 5 | mj-love-never-felt-so-good | | | | | | | |
| 6 | weeknd-as-you-are | | | | | | | |
| 7 | styles-golden | | | | | | | |
| 8 | grande-no-tears-left-to-cry | | | | | | | |
| 9 | ocean-pink-and-white | | | | | | | |
| 10 | aiko-while-were-young | | | | | | | |
| 11 | onedirection-what-a-feeling | | | | | | | |
| 12 | grande-everytime | | | | | | | |
| 13 | styles-cherry | | | | | | | |
| 14 | khalid-8teen | | | | | | | |

Shelf false-start check: all 14 sleeved discs on the shelf, empty platter, 5 min. Spurious detections: ____

If a puck or angle interferes, **redesign the mount** (all-plastic cap, alignment mark)
rather than relaxing `stable_reads` or `removal_grace_ms`.

## Gate D — Electrical bench

| Check | How | Observed | Pass? |
| --- | --- | --- | --- |
| Speaker pairs not shorted | multimeter L+/L−, R+/R− (≈ 3–4 Ω) | | |
| No speaker terminal to GND | continuity, power off | | |
| Left/right correct | `record-console speaker-test` | | |
| No under-voltage at max volume | full song at 85, then `vcgencmd get_throttled` → `0x0` | | |
| 5 V rail at the Pi under load | meter at the 5 V pin during loud passages | | |
| Temperature after 30 min playback | `record-console diagnostics` | | |
| No buzz / hum / pops at start-stop | listen at 30 and 85 | | |
| SPI + I²S + encoder together | play, turn knob, swap records | | |

## Gate F — Gift reliability

| Scenario | Expected | Observed (timestamps) | Pass? |
| --- | --- | --- | --- |
| Cold boot, no record | breathing → dim glow within ~__ s | | |
| Cold boot with record mounted | plays once | | |
| Rapid swap ×10 | each new song once, never two at once | | |
| Remove during play | stops within ~0.7 s | | |
| Unknown tag | no music, triple flash | | |
| Song ends with disc mounted | stays quiet; press replays | | |
| Knob: volume with/without record | works in both | | |
| Knob: short press | pause/resume | | |
| Knob: hold 3 s | rapid pulse → LED off → safe to switch off | | |
| Pull power while idle (×3) | boots normally afterwards, enrolments intact | | |
| Wi-Fi off / no network | local mode unaffected | | |
| Reader cable unplugged & replugged | fault blink → recovers, music unaffected | | |
| Spotify unavailable (if enabled) | error signal; local records still play | | |
| 14 sleeves fit the shelf, slide out cleanly | | | |
