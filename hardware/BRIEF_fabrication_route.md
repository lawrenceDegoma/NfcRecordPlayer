# Brief for the hardware agent: fabrication route and changes since Rev A

From the firmware/bench session, 2026-12-08. These decisions were made with the owner. Please update
`BUILD.md` / `cabinet.scad` to match, or push back where something won't work.

## 1. Goal and deadline

- The owner will only give the console as a **completely finished product** (walnut cabinet, labels,
  sleeves). Target: **Dec 25, 2026**. A slip into January is acceptable; an unfinished gift is not.
- Build quality and looks matter as much as function.

## 2. The builder and the tools

- First-time woodworker and first-time solderer.
- **No workshop, no router, no table saw, no 3D printer.** Has a drill.
- Willing to buy hand tools: 3″ bi-metal hole saw + arbor, brad-point bits, countersink, 4–6 bar
  clamps, combination square, pull saw + mitre box, sanding block, utility knife, veneer roller, PVA
  (Titebond II/III).
- Wood route the owner prefers: **plywood panels from Home Depot**, possibly Baltic birch or
  walnut-faced ply from a lumber yard or Rockler. Home Depot's panel saw is rough (about ±3 mm,
  chipping), so final sizes come from either a **lumber-yard cut-to-size service** working from your
  cut list, or careful hand cuts with a pull saw and mitre box. The largest piece is about 352 × 160.
- 3D printing route is undecided: buy a small printer (e.g. Bambu Lab A1 mini) or use an online
  service (1–2 weeks shipping). Assume **at least one reprint** of the platter, post and cap.

## 3. Design changes requested

1. **Re-dimension for real panel thicknesses.** US stock is ¼″ (about 5–6 mm actual) and ⅜″ (about
   9 mm; not every store has it) or ½″ (about 12 mm). Parametrize `cabinet.scad` on *measured*
   thickness, and **recheck both pods' net volume** against the 1.3–1.5 L target.
2. **Remove router-only features.** No rabbets, routed slot vents or routed counterbores. Use butt
   joints with glued cleats or corner blocks; a **drilled hole grid behind mesh** for the vent banks;
   drilled and countersunk screw holes; threaded inserts only where a drill can set them.
3. **Speaker cutouts with a 3″ (76.2 mm) hole saw**, sanded to fit the ~77.5 mm cutout. Confirm
   against the real PC83-4 flange when it arrives (it's in Batch 2).
4. **NFC window, 60 × 60:** drill the corners, coping-saw between them, then file. Keep the
   1.5–2 mm nonmetallic printed skin and the all-plastic snap cap.
5. **Finish method: give the owner a recommendation.** Either peel-and-stick walnut veneer over
   ply (wraps joints, but corners need care) or walnut-faced ply with iron-on walnut edge banding
   (easiest, costs more). Then wipe-on satin polyurethane. Charcoal accents as designed.
6. **An exact cut list** with tolerances that a lumber yard can cut from.
7. **A day-by-day schedule from Dec 8**, with glue and finish cure times and print iterations, and
   the latest safe start date for each step.
8. **A Batch 3 shopping list:** materials plus the tools above (drill excluded), with quantities and
   where to buy each (Home Depot first).

## 4. Electronics changes that affect the cabinet

- **Amplifier:** the Adafruit 6513 (stereo) was out of stock everywhere checked. **Two Adafruit 3006
  mono MAX98357A boards** are ordered from DigiKey instead, plus a 470 kΩ resistor for right-channel
  select. They share BCLK/LRC/DIN. The left board's SD goes to Vin; the right board's SD goes to Vin
  through 470 kΩ. The sled needs room for **two small boards + one resistor** instead of one board.
  Measure them on arrival. Speaker outputs stay bridge-tied: **never connect a speaker − to ground**.
- **NFC reader:** the **Waveshare PN532 NFC HAT**, a standard HAT outline (about 65 × 56.5 mm; measure
  it). Its antenna is the large square on one side of the board. It will be **wired, not stacked** on
  the Pi (it would cover the I²S and encoder pins). Size the carrier for this board, with the antenna
  centered on the tag path behind the window.
- **Tags:** 25 mm NTAG213 on the **back** of each disc, center about 16 mm from the hole, lined up with
  the disc's molded triangle mark. Bench result on disc 1, with no skin or puck, held flat on the
  antenna: 0.30 s detection at 0/90/180/270°, **5 min stationary with zero dropouts**. The real Gate A
  still needs the printed skin and cap.
- **Discs:** 4-inch PVC blanks. The flat label area on the front is only about 44 mm across. 12 are on
  hand; a second pack is still needed (owner to order). Measure the real diameter and hole for the
  platter and post.
- **Deferred to Batch 3:** encoder (EC11, or a KY-040 module; check KY-040 width against the 20 mm
  channel), status LED, DC power switch, and a **panel-mount** barrel jack. Only a screw-terminal
  inline jack adapter has been bought.
- **Power (Batch 2, ordered):** Mean Well 5 V desktop adapter (exact model to be recorded on arrival),
  IEC cord, 2 inline fuse holders, micro-USB pigtail, lever connectors.

## 5. Unchanged constraints

Two independent sealed pods. Nothing metallic near the NFC antenna path. The supply brick stays
outside the cabinet. Mains stays in the brick. Label harness ends. Serviceable rear door.

## 6. Current inventory

See [INVENTORY.md](INVENTORY.md) (committed as of `b63fbca`).
