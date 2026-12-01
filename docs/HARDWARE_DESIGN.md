# Upright NFC Record Console — Hardware & Enclosure Design

**Revision:** A / 2026-11-21  
**Status:** Design for prototyping. Exterior dimensions and the software-facing electrical interfaces are fixed for Rev A; **speaker chamber geometry, NFC stack-up, magnet retention, and every drill/cut location still require a measured prototype and CAD interference check before cutting the finished cabinet.**  
**Units:** millimeters unless otherwise noted.

## Diagram pack

- [Rev A concept blueprint, vector SVG](BLUEPRINT.svg) and [PNG preview](BLUEPRINT.png) — front elevation, side section, internal plan.
- [Electronics logical wiring map, vector SVG](WIRING_DIAGRAM.svg) and [PNG preview](WIRING_DIAGRAM.png).
- These figures depict the engineering intent, not final toolpaths. Confirm actual part footprints and test gate results before fabrication.

## 1. Approved experience and constraints

One integrated, continuous-width cabinet with a **vertical, non-rotating faux-vinyl platter on the top** and an **open record shelf below**. Walnut/black aesthetic. The recipient takes a record from the shelf, mounts it on the upright platter, installs a small magnetic center retaining puck, and the **one corresponding song** begins. Removing the record pauses/stops according to the configurable setting (default: stop). A physical rotary control adjusts volume and presses to pause/resume. No LCD, no phone required for ordinary playback.

The launch collection contains **14 unique songs**, each on its own 4-inch decorative PVC disc. Plan physical storage for 20–25 sleeved discs. No platter motor. The decorative tonearm is an independently removable piece; it is not required to start music in the MVP.

## 2. Mechanical datum and exterior dimensions

Coordinate system for the front elevation: `x` from left side, `y` from **top downward**, `z` from **front inward**. Origin is the upper-left-front outer corner. All reported circles use front-elevation centers in this coordinate system.

| Feature | Rev A dimension / layout |
| --- | --- |
| Outside width × height × depth | **280 W × 370 H × 160 D** (11.0 × 14.6 × 6.3 inches) |
| Shell | 9 mm Baltic birch ply or equivalent stable plywood, walnut veneer/finish |
| Rear | 6 mm removable upper service panel; 6 mm fixed lower back |
| Front baffle | 9 mm plywood upper baffle, veneered/black finished |
| Upper cavity | From `y=9` to divider at `y=221`: **212 high** (before brackets) |
| Divider | 9 mm panel occupying `y=221..230` |
| Lower shelf cavity | From `y=230..361`: **131 high**, 262 wide before trim |
| Lower shelf | Open front, shallow 4 mm lip, optional removable single divider; felt base and tilted backstop |
| Platter, stationary | **118 mm OD** black 3D printed, `x=140, y=82` |
| Record | **105 mm nominal OD**, thickness ~1.9 mm, 3 mm existing center hole; confirm physical measurements |
| Speakers | Two Dayton PC83-4: **77 mm cutouts**, nominal center positions `(68,167)` and `(212,167)` |
| Volume knob | EC11 encoder, center `(140,190)`; knob outer diameter ~20–22 mm |
| Decorative tonearm | Pivot around `(244,54)`; end near `(201,122)`; check grille interference |
| NFC window | Nominal 60 × 60 mm **non-metallic thin-window area behind platter**; board footprint determined after selected PN532 is measured |
| Cabinet feet | 4 non-slip silicone feet, 3–5 mm tall, underneath |

**Why depth increased from the earlier 140 mm concept:** The 3-inch speakers need independent sealed air volumes and enough mounting depth. 160 mm gives us a reasonable chance of reaching the manufacturer's ~0.05 ft³ (1.42 L) sealed-box guidance **per speaker**, while preserving an upright tabletop form factor. The enclosure is not yet acoustically simulated or physically verified.

### Front elevation (Rev A)

- Platter 118 mm OD, actual 105 mm record sits centered; its center is at `(140,82)`.
- Speaker center distance is 144 mm, with the speaker grilles located below the platter to avoid visual crowding.
- Top baffle is one matte-black face between wood borders.
- The shelf starts at `y=230`, directly beneath the 9 mm divider. A 115–118 mm sleeve will have 13–16 mm of nominal headroom, before accounting for trim or sleeve tilt. Keep the *usable vertical opening* >= 123 mm.
- Storage should present the sleeves facing outward, one behind the next like a tiny record shop. The 160 mm body depth provides enough space to fan the sleeves when browsing. Never assume 25 sleeves fit until actual sleeve stock/thickness is measured.

### Side section (Rev A)

- Exterior depth: 160. Front baffle: 9. Service rear panel: 6. Nominal working depth between those panels: 145.
- Plan a rear wiring service path and a sealed acoustic wall for each speaker: **the two speaker back cavities must NOT be open to each other, to the record shelf, or to the electronics compartment**.
- NFC needs a *separate sealed thin front window*, not the full 9 mm wooden baffle between antenna and tag. This is mechanically and electrically important.
- Support the bottom records with a felt liner and a removable inward-leaning rack/backstop (~8°–10°). Add anti-tip feet and optionally a discreet rear wall anchor if appropriate for the placement; this is a tabletop device, **not** intended to hang on a wall.

## 3. Record format, sleeves, and mounts

### Blank PVC discs

Target purchased blanks: 4-inch faux decorative vinyl, approximately **105 mm outer diameter, 1.9 mm thick, existing 3 mm hole** (example listing below). Confirm with calipers before producing dimension-specific CAD. They are **decorative PVC, not playable phonograph records**; no needle or motor is used.

Each disc gets:

1. An approximately 45–48 mm diameter circular printed front label; leave access to the 3 mm hole.
2. A single **25 mm NTAG213 NFC sticker** on the **back**, with sticker center ~16 mm radially outward from the center hole. This avoids cutting the NFC antenna around the spindle.
3. A customized outer square card sleeve, nominal **115 × 115 mm external**, roughly 116–118 mm if using thicker paper. Use cardstock (~250–300 gsm) or thin folded paper, not bulky boxes.
4. A stable printed record number `01`–`14` and the song/artist metadata on the sleeve.

Because the tag antenna is slightly off-center, do not assume orientation-free scanning. Test with 0°, 90°, 180°, and 270° rotations. If the selected reader doesn't reliably read at every angle, use a tiny orientation arrow on the label + a corresponding platter alignment mark, or refine the tag/reader position. Do not solve this by drilling the tag or mounting the reader behind metal.

### Platter / puck detail

- Platter: 118 mm OD, 4–5 mm nominal print thickness except for an **NFC reader window of ~1.5–2 mm thin plastic**. Matte black PLA/PETG; no metal foil/paint behind NFC.
- Center locating spindle: design a *replaceable* printed post nominal 2.8–2.9 mm diameter, matching a measured 3 mm disc hole without stress. The post is keyed to the platter, and a shoulder prevents the disc from rubbing the face excessively.
- Retaining puck: 14–18 mm diameter, removable, made in plastic with a **small captured magnet** and small mating ferrous insert (or magnet) inside the platter. Encapsulate magnets so they cannot come loose or become a swallowing hazard. No exposed sharp edges.
- Keep any magnet/metal footprint at the center as small as mechanically possible; metallic material can detune the NFC antenna. Test scanner *with the real puck installed*. If NFC becomes unreliable, prioritize scanning and switch to an all-plastic snap-fit or quarter-turn center cap — still visually premium, and less risky.
- Make platter, spindle, puck, and NFC carrier independent replaceable STLs rather than bonding them permanently into the wood.
- No record rotation. No load-bearing tonearm stylus. A dummy arm must not touch the disc label with significant force.

## 4. Audio system and acoustic implementation

**Drivers:** 2× Dayton Audio PC83-4 full-range 3-inch, 4 Ω. Product specifications indicate **77 mm baffle cutout** and approximately **46–50 mm mounting depth**; verify the CAD drawing on the actual received driver and screw-hole pattern.  
**Amplifier:** Adafruit Stereo I²S 3 W breakout, product **6513** (dual MAX98357A). Standard I²S audio, about 3 W/channel into 4 Ω at relatively high distortion; plan a conservative maximum volume. This is a good compact desktop listening experience, not a subwoofer system.

**Sealed acoustic chambers — important gating design:**

- **Two independent sealed speaker enclosures**, target approximately **1.3–1.5 liters net internal volume each** after subtracting driver/bracing displacement. The published staff recommendation for PC83-4 is ~0.05 ft³ ≈ 1.42 L sealed, **per driver**.
- Preliminary side-pod exterior bounding box for each speaker is approximately **115 W × 155–163 H × 125–130 D**. The detailed profile must be finalized in CAD around the center electronics corridor, NFC window, front baffle, and rear service clearance. This bounding envelope is NOT a pre-approved CNC cut list for the chamber.
- Use 6–9 mm rigid walls; joints sealed with wood glue or appropriate sealant; foam gasket at speaker flanges; small amount of polyester fiber fill / acoustic felt. **No shared rear chamber**.
- Mount each speaker securely to the baffle with the manufacturer's screw pattern and a gasket; ensure no fastener enters electronics or NFC wiring.
- Because the NFC board overlaps the nominal inner-front corners of the two speaker pod envelopes, create **sealed local relief pockets** around the NFC board *without puncturing either acoustic chamber*. Model those reliefs and compute net volume before fabrication.
- Check frequency response, panel buzz, and rattling of records at moderate volume. If the 1.42 L net chambers cannot fit after detailed CAD, either increase cabinet depth by 10–20 mm or use a smaller driver/accept reduced bass — **do not silently eliminate sealed cavities**.
- Avoid grilles/fabric that obstruct the 3-inch driver cones. Use metal perforated speaker grilles with rubber isolation or wood grille cutouts with acoustically transparent cloth.

## 5. Electronics and pin map

| Component / signal | Pi BCM GPIO | Pi physical pin | Notes |
| --- | ---: | ---: | --- |
| PN532 SPI SCLK | 11 | 23 | Shared SPI clock |
| PN532 SPI MOSI | 10 | 19 | SPI data to reader |
| PN532 SPI MISO | 9 | 21 | SPI data from reader |
| PN532 SPI CS (software) | 5 | 29 | Use `board.D5` via Blinka in Python |
| PN532 3.3 V | — | 1 | **3.3 V logic; verify module board voltage specs** |
| PN532 ground | — | 6 | Common ground |
| MAX98357A stereo I²S BCLK | 18 | 12 | Do not confuse I²S with I²C |
| MAX98357A stereo I²S LRCLK | 19 | 35 | Audio channel clock |
| MAX98357A stereo I²S DIN | 21 | 40 | Audio data |
| Amplifier 5 V | — | external fused 5 V branch | Must not draw speaker current from a small GPIO rail jumper |
| Amplifier ground | — | common power ground | Star return / avoid noise loops |
| EC11 encoder A | 22 | 15 | Software pull-up; debounce |
| EC11 encoder B | 23 | 16 | Software pull-up; debounce |
| EC11 encoder press | 27 | 13 | Short press pause/resume; long press clean shutdown |
| Status LED | 25 | 22 | Series resistor sized for LED / 3.3 V GPIO |
| Optional tonearm Hall switch | 17 | 11 | Feature flag off by default |
| Optional rear shutdown button | 26 | 37 | Only if a separate dedicated button is chosen |

Use **SPI** for the PN532 on a Raspberry Pi (Adafruit explicitly prefers SPI for reliability). Different clone boards have different switch/jumper labels; follow the **actual module's** switch legend. Do not assume a given PN532 clone has the same physical dimensions or voltage regulator as Adafruit's breakout. I²S amplifier speaker outputs are bridge-tied: **neither speaker terminal is ground**; connect each driver only across its designated L+/L− or R+/R− terminals.

### Power plan

- **Certified/regulatory-listed external 5 V, 5 A regulated supply**, with 5.5 × 2.1 mm center-positive DC barrel plug. Keep **all mains wiring external**.
- Panel-mount barrel jack rated for the expected current; appropriately rated low-voltage switch and fused distribution board. Separate fused branch to the Pi's power input (micro-USB) and to the amplifier; use proper cable gauge and maintain common ground. Do not casually back-feed the Pi through GPIO 5 V.
- At boot the device starts when low-voltage supply is enabled. Long press the knob tells Linux to shut down gracefully, then the owner uses the physical rear DC switch to cut power (or waits for an explicitly wired power-management board in a later revision). **A software-only button is not a true mains/power cut-off.**
- Add accessible rear power switch, strain relief, and test for brownouts and amplifier-induced resets.
- Keep amplifier and supply leads away from NFC RF antenna. Route speaker wiring as paired runs, and keep wires away from moving/accessible components.

## 6. Wood cutting schedule (pre-CAD for outer shell ONLY)

This is a **nominal panel schedule** for a shell assembled with top/bottom capping the two side panels. All cuts must be reconciled with the exact joinery, front baffle rabbet, finish thickness, and rear-panel mounting method.

| Part | Qty | Nominal dimensions | Material |
| --- | ---: | --- | --- |
| Top panel | 1 | 280 × 160 × 9 | Walnut-veneered birch ply |
| Bottom panel | 1 | 280 × 160 × 9 | Same |
| Side panels | 2 | 352 × 160 × 9 | Same |
| Upper baffle | 1 | 262 × 212 × 9 | Birch ply, dark finish |
| Horizontal divider | 1 | 262 × 154 × 9 | Birch ply |
| Removable upper service back | 1 | 262 × 212 × 6 | Ply, with access screws |
| Lower shelf back | 1 | 262 × 131 × 6 | Ply; fixed (trim as needed) |
| Speaker enclosures | 2 | **CAD-dependent** | 6–9 mm plywood or printed sealed pods |
| Platter, mounting post, retaining puck | 1 set | **CAD-dependent** | 3D print, small captured magnet/insert |
| Shelf felt liner/backstop | 1 set | Fits 262 × ~140 floor | Felt, thin wood/printed frame |

**Never cut the finished front baffle using this schedule alone**. The speaker frame screw pattern, tonearm pivot, NFC board footprint, knob shaft, and grille geometry must be verified using received parts. Allow clearance for screws and tool access.

## 7. Aesthetic / finish

- Walnut veneer or dark walnut stain over quality plywood, matte/satin clear finish.
- Upper front in charcoal or matte black, no visible screws where possible.
- Black stationary platter with a subtle narrow rim and concentric groove detail.
- Tiny metallic-looking center puck and knob; warmth from one diffuse warm-white status LED.
- Front grille fabric in charcoal with discrete symmetric perforations. Do not place a large LCD on the face.
- Shelf felt backing to avoid sleeve scuffs. Small engraved or printed logo/nameplate is optional; do not invent a recipient name.

## 8. Purchase list and cost allowance (USD)

*Budgetary estimates, November 2026; excludes tools, shop labor, taxes, shipping, commercially licensed songs, and any outsourced printing.*

| Item | Qty | Planning amount |
| --- | ---: | ---: |
| Raspberry Pi Zero 2 W with header (Pi 3 B+ can prototype) | 1 | $18–25 |
| 32–64 GB microSD | 1 | $8–15 |
| PN532 SPI NFC reader | 1 | $12–28 (genuine Adafruit costs more) |
| NTAG213 25 mm stickers | 20+ | $8–15 |
| Dual MAX98357A Adafruit stereo I²S amplifier 6513 | 1 | $10 |
| Dayton PC83-4 4 Ω drivers | 2 | $31–40 |
| Regulated certified 5 V/5 A supply, jack, fuse/branch distribution | 1 set | $25–40 |
| EC11 encoder + button, status LED, Hall sensor optional | 1 set | $7–15 |
| Wire, headers, disconnects, speaker gaskets, screws, feet | 1 set | $15–25 |
| Faux-vinyl 4-inch 12-packs (need 14, buy **2×12**; 10 spare) | 2 | $30–36 |
| Printed labels, cardstock sleeves | 14+ | $10–25 |
| Cabinet plywood, veneer, finish, speaker cloth | 1 set | $30–65 |
| 3D printing, inserts, trapped magnet, prototypes | 1 set | $15–35 |
| **Estimated project subtotal** | | **~$220–375**, depending on sourcing and materials |

More realistic target for a careful gift build: **$250–300 before tools/labor**. The former $150–235 quick estimate was optimistic for the full two-speaker cabinet with 14 personalized PVC records and finished woodwork.

Representative references:

- Decorative 105 mm faux PVC blanks: https://www.lowes.com/pd/Unique-Bargains-12Pcs-Blank-Vinyl-Records-4-Inch-Fake-Record-Vintage-Decoration-PVC-Plain-Faux-Retro-for-Home-Studio-Room-Wall/8210797
- Dayton Audio PC83-4: https://www.daytonaudio.com/product/1540/pc83-4-3-full-range-poly-cone-driver
- PC83-4 sealed-box guidance (0.05 ft³): https://www.parts-express.com/Dayton-Audio-PC83-4-3-Full-Range-Poly-Cone-Driver-295-154
- Adafruit stereo amp product 6513: https://www.adafruit.com/product/6513
- PN532 SPI setup: https://learn.adafruit.com/adafruit-pn532-rfid-nfc/python-circuitpython
- NFC Raspberry Pi reference: https://learn.adafruit.com/nfc-raspberry-pi-media-player
- Raspberry Pi Zero 2 W size: https://www.raspberrypi.com/documentation/computers/zero.html
- Example listed 5 V/5 A supply: https://www.pololu.com/product/1462

## 9. Fabrication and verification gates

**Gate A — Tag and reader before final platter.** Measure blank dimensions. Stick a 25 mm tag 16 mm off-center; test through PVC and a 1.5–2 mm printed panel. Confirm 4-angle detection and with retaining magnet assembled; adjust as needed. Requirement: 14 tags reliably identified within ~1 second at normal use positions, with no false starts when stored in the shelf.

**Gate B — Physical mockup.** Cardboard/foam-core outer shell at 280 × 370 × 160. Fit 115 mm sleeves, test picking one from the shelf, inspect platter and knob hand clearance. Confirm center location and retention. Verify center puck retains a disc during gentle tabletop bumps and does not damage the PVC.

**Gate C — Acoustic CAD.** Validate exact driver datasheet geometry and model both airtight 1.3–1.5 L net chambers, the board footprints, wire channels, and NFC window. If impossible, change cabinet depth/driver, record the revision, and update all diagrams.

**Gate D — Electrical bench.** PN532 + audio + knob simultaneously with no pin collisions; run a full song without Pi undervoltage, buzz, or overheating. Measure 5 V rail while loud passages play.

**Gate E — Final cabinet.** Cut wood after gates A–D. Seal speaker enclosures; gasket driver flanges; install removable service back; keep vents confined to the electronics area.

**Gate F — Gift reliability.** Test all 14 discs, rapid swap, remove during play, unknown tag, unplug while idle, orderly shutdown, cold boot, Wi‑Fi unavailable (local mode), and Spotify unavailable (Spotify mode). The receiver should not need SSH or a terminal for everyday use.

## 10. Exclusions / risks

- Do not laser-cut, laser-engrave, or heat-cut PVC blanks; PVC can emit corrosive/hazardous fumes.
- Do not drill through an NFC sticker antenna.
- Speaker enclosure sizes are only engineering envelopes until actual CAD volume/interference validation.
- Avoid exposed loose rare-earth magnets, sharp sheet metal, and mains wiring inside the cabinet.
- Tracks must be locally supplied from lawfully obtained files or played through a service integration compliant with its terms. NFC stickers contain IDs, not commercially copyrighted audio.
- Spotify's headless Soloist build currently expires after ~90 days and must be replaced. For a gift, local-file playback is the durable default and Spotify is optional.
