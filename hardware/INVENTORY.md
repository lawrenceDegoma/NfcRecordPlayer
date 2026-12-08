# Hardware inventory

Updated December 8, 2026. Use this list alongside the [build guide](BUILD.md) to decide what still needs buying.

## Batch 1 — on hand

| Item | Quantity | Status |
|---|---:|---|
| Raspberry Pi Zero 2 W with header | 1 | Delivered. OS installed and the console service running (bench). |
| iUniker 5 V / 3 A micro-USB power adapter with inline on/off switch | 1 | Delivered. Bench supply only: the cabinet uses the Mean Well 5 V barrel supply below. |
| Waveshare PN532 NFC HAT | 1 | Delivered. Set to SPI (I1 = H, I0 = L; DIP 1–4 ON, 5–8 OFF). Bench-tested: firmware 1.6 responds. |
| Blank records, 4-inch PVC | 12 | Delivered. **2 short of 14.** |
| NFC stickers, ordinary and metal-safe | Both types | On hand. Use one type on all 14 discs, on the back, ~16 mm from center. |
| 64 GB microSD card | 1 | In the Pi |

## Batch 2 — ordered

| Item | Quantity | Status | For |
|---|---:|---|---|
| Mean Well 5 V desktop power adapter (2.1 × 5.5 mm, center-positive) | 1 | Ordered | Cabinet power. Record the exact model and amps here when it arrives. |
| Amazon Basics 6 ft PC power cord (IEC C13) | 1 | Ordered | Mains cord for the Mean Well |
| 5.5 × 2.1 mm female barrel jack to screw terminals, 5 A | 1 | Ordered | Power harness input |
| Lever wire connectors | 1 pack | Ordered | Power harness splices |
| Inline fuse holders, 18 AWG | 2 | Ordered | One per branch (Pi, amplifier). Check whether fuses are included. |
| Micro-USB male 2-pin pigtail, 22 AWG, 3 A | 1 pack | Ordered | Pi power branch |
| Dayton Audio PC83-4 3" full-range drivers, 4 Ω | 2 | Ordered | Speakers |
| Multimeter | 1 | Ordered | Gate D safety checks before first power-on |
| ELEGOO 120 Dupont jumper wires (M-F, M-M, F-F) | 1 kit | Ordered | Bench wiring |
| Adeept GPIO expansion board, 830-point breadboard, 40-pin ribbon, 65 jumpers | 1 kit | Ordered | Bench wiring: the NFC HAT covers the whole header when stacked |
| Soldering station | 1 | Ordered | Amplifier header pins and terminal blocks |
| Adafruit 3006 MAX98357A mono I²S amplifier (DigiKey 1528-1696-ND) | 2 | Ordered (DigiKey) | Stereo as two mono boards on one I²S bus. Header and terminal block ship loose (solder). |
| 470 kΩ ¼ W resistor (Stackpole CFM14JT470K) | 10 | Ordered (DigiKey) | Right-channel select: SD → Vin through 470 kΩ (expect ~0.8–1.4 V on SD). Left board: SD → Vin directly (~5 V). Measure both before connecting speakers. |

## Still needed

| Item | Quantity | Priority | Notes |
|---|---:|---|---|
| Blank records (same size as the first pack) | 12-pack | Needed for 14 | Need 2 more plus spares |
| Speaker wire, 18/2 stranded (or 18/2 lamp cord) | ~2 m | Needed for audio | Home Depot |
| Wire stripper covering 22–18 AWG | 1 | Needed for wiring | Home Depot |
| EC11 / KY-040 rotary encoder with push switch, knob | 1 | Deferred | Volume, pause and shutdown. The console runs without it. |
| Diffused status LED and resistor | 1 | Deferred | Choose warm white or amber on the bench |
| Panel or inline DC power switch | 1 | Deferred | Choose with the cabinet. Until then, unplug the adapter after shutdown. |
| Cabinet materials, platter/cap/post prints, labels, sleeves | — | Batch 3 | After the parts are measured and the cardboard mockup (Gate B) passes |
