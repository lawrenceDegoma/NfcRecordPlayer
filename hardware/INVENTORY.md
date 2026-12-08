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

## Still needed now

| Item | Quantity | Notes |
|---|---:|---|
| **Blank records, 4-inch** (same size as the first pack) | 12-pack | Need 2 more plus spares. Long lead: order first. |
| Speaker wire, 18/2 stranded (or 18/2 lamp cord) | ~2 m | Home Depot |
| Wire stripper covering 22–18 AWG | 1 | Home Depot |
| 3 A mini blade fuses | 2–4 | Home Depot; only if the inline holders came without fuses |
| Library card and MakerSpace liability form | — | Free. Confirm whether the 3D-print limit is 4 h **per print** (assumed) or per week. |

## Batch 3 — to buy

**⟳ confirm** = wait for the hardware agent's redesign (plywood thickness, finish method) or for
the real parts (screw and terminal sizes) before buying. 3D printing and Cricut cutting are free at
the local library MakerSpace (2 prints/week, up to 4 h each, `.stl` only; Ultimaker printers with
Cura on site), so no printer or print-shop order is needed.

### Wood and finishing

| Item | Qty | Where | Notes |
|---|---:|---|---|
| Plywood project panel, ⅜″ (≈9 mm), 2 × 4 ft | 1 | Home Depot / lumber yard | ⟳ confirm thickness; Baltic birch preferred |
| Plywood project panel, ¼″ (≈6 mm), 2 × 4 ft | 1 | Home Depot | Back, pod walls, service cover |
| ⅛″ hardboard or plywood, small panel | 1 | Home Depot | Electronics sled (grille frames can be printed instead) |
| Square hardwood strip, ¾″, 3 ft | 1 | Home Depot | Corner blocks and cleats |
| Walnut veneer, peel-and-stick, 24 × 48″ | 1 | Rockler / Amazon | ⟳ confirm: or walnut-faced ply instead |
| Walnut iron-on edge banding, ¾″ roll | 1 | Home Depot / Rockler | Exposed ply edges |
| Wood glue (Titebond II or III), painter's tape | 1 each | Home Depot | |
| Charcoal satin paint sample + foam brushes | 1 | Home Depot | Baffle, platter rim, grille frames |
| Satin clear coat (Wipe-On Poly or Polycrylic) + lint-free rags | 1 | Home Depot | ⟳ confirm with the hardware agent |
| Sandpaper 120 / 180 / 220 / 320 | 1 each | Home Depot | |

### Speaker chambers and grilles

| Item | Qty | Where | Notes |
|---|---:|---|---|
| Acoustic grille cloth, black/charcoal knit | ¼ yd | Parts Express / Amazon | Circles cut on the library Cricut |
| Grille peg and cup set | 8 | Parts Express / Amazon | Hidden grille mounts |
| Closed-cell foam gasket tape, ⅛″ × ½″ | 1 roll | Home Depot / Amazon | Driver flange seal |
| Polyester fibre fill or acoustic felt | small bag | Craft store / Amazon | Inside the pods |
| T-nuts or threaded inserts + machine screws for drivers | 8 sets | Home Depot | ⟳ confirm against the real driver holes |
| Clear silicone sealant | 1 tube | Home Depot | Seal wire penetrations |
| Black fibreglass window-screen patch | 1 | Home Depot | Vent backing (non-metal) |

### Power, controls and wiring

| Item | Qty | Where | Notes |
|---|---:|---|---|
| Panel-mount 5.5 × 2.1 mm DC jack, ≥ 5 A | 1 | Amazon / DigiKey | Rear door |
| Panel-mount rocker switch, DC, ≥ 5 A | 1 | Amazon / DigiKey | Rear door |
| EC11 rotary encoder with push switch | 2 | Amazon / DigiKey | Bare encoder fits the 20 mm channel; 1 spare |
| 20 mm brass knob | 1 | Amazon | ⟳ match the encoder shaft (6 mm D or knurled) |
| Diffused 5 mm LEDs (warm white + amber) and resistor assortment | 1 pack each | Amazon | Pick on the bench |
| 5 mm LED panel bezel/clip | 2 | Amazon | |
| 22 AWG stranded hookup wire, several colours; heat-shrink assortment | 1 each | Amazon / Home Depot | |
| 2-pin JST-SM pre-wired plug pairs | 5 pairs | Amazon | Unpluggable harnesses, no crimping |
| Speaker spade terminals | 4 | Amazon / Home Depot | ⟳ match the driver tabs, or solder |
| M2.5 nylon standoff and screw kit | 1 | Amazon | Pi, amps, reader |
| M3 threaded inserts + M3 machine screws | 1 small kit | Amazon / Home Depot | Rear-door screws |
| Adhesive cable-tie mounts + small zip ties | 1 pack | Home Depot | |
| Rubber feet (4), felt dots, 2 rear bumpers | 1 set | Home Depot | |

### Printing and cutting supplies (for the library MakerSpace)

| Item | Qty | Notes |
|---|---:|---|
| Matte black PLA, **2.85 mm** (Ultimaker size) | 1 kg (optional) | Only if the library's colours don't suit and bringing your own is allowed |
| Printable matte sticker paper (inkjet or laser) | 1 pack | 14 centre labels, cut on the Cricut. Ask whether the library has a printer for Print Then Cut. |
| Cardstock, 250–300 gsm, 12 × 12″ | 1 pack | 14 sleeves, cut and scored on the Cricut |
| Plain paper | — | Full-size drilling templates for the front panel |

### Tools (drill on hand)

| Tool | Qty | Notes |
|---|---:|---|
| 3″ bi-metal hole saw + arbor | 1 | Speaker holes |
| Brad-point bit set + countersink bit | 1 each | |
| Bar clamps, 12″ or longer | 4–6 | |
| Combination square, steel rule or tape measure | 1 each | |
| Digital calipers | 1 | Ply thickness, disc hole, driver flange |
| Pull saw + mitre box | 1 | Skip if a lumber yard cuts to size |
| Coping saw + small file set | 1 each | NFC window |
| Sanding block, utility knife + blades, veneer roller | 1 each | |
| Safety glasses, dust mask | 1 each | |
