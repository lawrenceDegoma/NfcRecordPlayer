# Printed parts and paper templates

Everything to take to the library MakerSpace: STL files for the Ultimaker printers, plus 1:1
SVG/PDF templates for the Cricut and the drill.

> **Nothing here has been printed yet.** Dimensions marked `// MEASURE` in
> [`scad/measurements.scad`](scad/measurements.scad) are spec or seller defaults, not caliper readings.
> Print times are estimates until the library's Cura slices them. Week 1 exists to catch the
> differences.

![Platter, post, cap and clip in section, with the baffle and the reader behind](png/platter_section.png)

## Files

### STL, one print per plate (`stl/plates/`)

| File | Week | Contents | Est. time* | PLA |
|---|---|---|---:|---:|
| [`plateA_week1_coupons.stl`](stl/plates/plateA_week1_coupons.stl) | 1 | Post-fit ladder, two NFC skin squares, HAT check piece, stack-up jig, snap sample (platter centre, post, cap, clip) | **1 h 46 m** | 22 g |
| [`plateB_week1_reader_carrier.stl`](stl/plates/plateB_week1_reader_carrier.stl) | 1 | Reader carrier + 2 spare clips | **43 m** | 10 g |
| [`plateC_week2_platter.stl`](stl/plates/plateC_week2_platter.stl) | 2 | Platter | **2 h 04 m** | 34 g |
| [`plateD_week2_post_cap.stl`](stl/plates/plateD_week2_post_cap.stl) | 2 | 2 posts, 2 caps, 3 clips (final + spares) | **17 m** | 3 g |
| [`plateE_week3_grille_frames.stl`](stl/plates/plateE_week3_grille_frames.stl) | 3 | Two Ø104 grille frames (optional) | **3 h 16 m** ⚠ | 42 g |

\*From the PrusaSlicer CLI with an Ultimaker-like profile
([`tools/ultimaker_like.ini`](tools/ultimaker_like.ini): 2.85 mm PLA, 0.4 nozzle, 0.2 mm layers,
2 walls, 5 top/bottom layers, 20 % grid infill, Cura-like speeds). Cura on site may differ by
±30 %. **Plate E is close to the 3.5 h limit.** If Cura shows more than 3 h 30 m, print one
[`grille_frame.stl`](stl/parts/grille_frame.stl) per slot (about 1 h 39 m each).

### STL, one file per part (`stl/parts/`)

For reprints or rearranging. Each part is already in its print orientation.

| File | Est. time | Notes |
|---|---:|---|
| [`platter.stl`](stl/parts/platter.stl) | 2 h 04 m | Front face down |
| [`post.stl`](stl/parts/post.stl) | 3 m | Tail down; use a brim |
| [`cap.stl`](stl/parts/cap.stl) | 6 m | Top down, fingers up |
| [`clip.stl`](stl/parts/clip.stl) | 1 m | Flat |
| [`reader_carrier.stl`](stl/parts/reader_carrier.stl) | 42 m | Baffle side down |
| [`grille_frame.stl`](stl/parts/grille_frame.stl) | 1 h 39 m | Front face down |
| [`coupon_ladder.stl`](stl/parts/coupon_ladder.stl) | 21 m | Pins 2.6–3.4 mm |
| [`coupon_skin_1p5.stl`](stl/parts/coupon_skin_1p5.stl), [`coupon_skin_2p0.stl`](stl/parts/coupon_skin_2p0.stl) | 12 m / 17 m | 40 × 40, label at the edge |
| [`coupon_hat_check.stl`](stl/parts/coupon_hat_check.stl) | 11 m | HAT outline, holes, antenna crosshair |
| [`coupon_stack_jig.stl`](stl/parts/coupon_stack_jig.stl) | 31 m | Board-to-skin distance of the real cabinet |
| [`coupon_platter_sample.stl`](stl/parts/coupon_platter_sample.stl) | 7 m | Ø24 platter centre with the real post socket |

### Source and tools

| File | Purpose |
|---|---|
| [`scad/measurements.scad`](scad/measurements.scad) | **The only file to edit after measuring.** Every measured value, marked `// MEASURE` or `SET FROM …`. Each part file includes it first. |
| [`scad/lib.scad`](scad/lib.scad) | All part modules and derived design constants |
| `scad/platter.scad`, `post_cap.scad`, `reader_carrier.scad`, `grille_frame.scad`, `coupons.scad` | One entry file per part, for opening in OpenSCAD |
| [`scad/plates.scad`](scad/plates.scad) | Plate layouts A–E |
| [`tools/build.sh`](tools/build.sh) | Re-export every STL and PNG (OpenSCAD 2025+ with the manifold backend) |
| [`tools/check_stl.py`](tools/check_stl.py) | Checks that every STL is watertight, consistently wound and on the bed, with the expected size and bed fit |
| [`tools/estimate_times.sh`](tools/estimate_times.sh) | Slicer time and filament estimates (PrusaSlicer CLI) |
| [`tools/make_templates.py`](tools/make_templates.py) | Regenerates the SVG/PDF templates from `measurements.scad` |
| `png/` | Previews: each plate, platter front/rear/section, post-and-cap section, carrier with the board, grille-frame rear |

### Paper / Cricut templates (`templates/`, 1:1, each with a 100 mm ruler and a 20 mm square)

| File | What | Material |
|---|---|---|
| [`centre_labels_x14.svg`](templates/centre_labels_x14.svg) / [`.pdf`](templates/centre_labels_x14.pdf) | 14 blank Ø44 labels with a Ø4 centre hole, laid out inside the Print Then Cut area | Matte printable sticker paper |
| [`sleeve_dieline_116.svg`](templates/sleeve_dieline_116.svg) / [`.pdf`](templates/sleeve_dieline_116.pdf) | 116 mm square sleeve: bottom fold, 6 mm glue flap, open right edge | 250–300 gsm card |
| [`grille_cloth_circle.svg`](templates/grille_cloth_circle.svg) / [`.pdf`](templates/grille_cloth_circle.pdf) | Ø146 cloth circle (frame Ø104 + 2 × (11 depth + 10 wrap)) with the frame outline. Cut two. | Acoustic knit |
| [`front_panel_template_fullsize.svg`](templates/front_panel_template_fullsize.svg) / [`.pdf`](templates/front_panel_template_fullsize.pdf) | Baffle drilling template, 262 × 212 panel on a 330 × 279 page | 11 × 17 / A3 paper, or Cricut 12 × 12 |
| [`front_panel_template_letter_2pages.pdf`](templates/front_panel_template_letter_2pages.pdf) | Same template split over two Letter pages with alignment crosses | Letter paper |

Line colours: **red = cut**, **blue dashed = score**, **black = draw/print marks**, **grey = notes
and ruler** (hide or delete before cutting).

## Measure first

Do this before plate A, or at least before plates B–D. Enter each value in
[`scad/measurements.scad`](scad/measurements.scad), then re-export with `tools/build.sh` (or ask the
coding agent to do it). Use digital calipers.

**Disc (a real blank from the pack)**
- [ ] Outer diameter (`disc_d`, spec 105)
- [ ] Thickness next to the centre hole (`disc_t`, spec 1.9)
- [ ] Centre hole (`disc_hole_d`, spec 3.0). The ladder on plate A gives the usable post size.
- [ ] Flat label area on the front (`disc_label_d`, spec 44)
- [ ] NFC sticker diameter and thickness (`tag_d` 25, `tag_t` 0.4)

**Waveshare PN532 NFC HAT.** Hold it with the **antenna face toward you**, as it will face the
baffle, and measure from the **lower-left corner** of the PCB.
- [ ] PCB length × width (`hat_l` × `hat_w`). **Resellers list 85 × 56 mm, not the 65 × 56.5 in
  the brief**, so the default is 85 × 56.
- [ ] The four mounting-hole centres (`hat_holes`). The default is the Pi HAT pattern, 58 × 49
  from (3.5, 3.5).
- [ ] Centre of the antenna coil (`hat_ant_c`). **The default (62, 28) is a placeholder guess.**
  Also measure the coil's outer size (`hat_ant_size`).
- [ ] Tallest part on the antenna face outside the middle 60 × 60, such as jumper pins or the DIP
  switch (`hat_front_clear`)
- [ ] Decide which long edge is up in the cabinet. The carrier must clear the pod roofs at y = 114.

**Kit hardware**
- [ ] Nylon M2.5 standoff body length (`standoff_l`, default 6), plus screw head diameter and height
- [ ] Screws for the platter and carrier: #4 shank and head (`wood_screw_d` 2.9, `wood_head_d` 6.0).
  Platter: 3 × #4 flat-head, **⅜″ long** for a 9 mm baffle. Carrier: 4 × #4 pan-head.

**Cabinet** (from the hardware redesign)
- [ ] Finished baffle thickness (`baffle_t`) and side/top thickness (`wall_t`)
- [ ] Driver flange across the flats, flange-plus-gasket thickness, surround rise; grille-peg shank
  (`drv_*`, `grille_peg_d`). Only needed for the grille frames.
- [ ] Encoder bushing and LED/bezel diameters. The drilling template marks these as MEASURE.

**Library** (ask when enrolling)
- [ ] Which Ultimaker model and bed size (`bed_x`/`bed_y`, assumed 215 × 190). Glass or textured plate?
- [ ] Is the 4 h limit per print? PLA or PETG, black available? May you bring 2.85 mm filament?
- [ ] Is there a printer for Cricut Print Then Cut, and a scoring wheel/stylus and fabric blade?

## Print plan

Two prints a week, each under about 3.5 h. Each plate is one STL that Cura opens with the parts
already arranged.

| Week | Print 1 | Print 2 | Before printing |
|---|---|---|---|
| **1** | **Plate A**: coupons (1 h 46 m) | **Plate B**: reader carrier (43 m) | A: none. B: measure the HAT holes and antenna centre and confirm them with the HAT check from A. If B's slot comes before A is tested, measure with calipers. |
| **2** | **Plate C**: platter (2 h 04 m) | **Plate D**: final post + cap (17 m) | Set `skin_t` from the skin test and `post_pin_d` from the ladder, confirm `baffle_t`, then re-export |
| **3** | Reprints of anything that failed, or **plate E** (grille frames) | Plate E or one frame | Measure the driver flange and surround |
| 4+ | Buffer | | Online print service as a last resort (1–2 weeks shipping) |

## Print settings

In Cura: **Ultimaker S3/S5 (or the model on site), AA 0.4 core, PLA**, profile **0.2 mm**
("Fast"/"Draft"; 0.15 "Normal" works but takes about 30 % longer). Use **20 % infill**, the default
walls, and **no supports anywhere**. Don't scale or rotate the plates: every part is already
oriented.

| Plate | Orientation (already set) | Supports | Adhesion | Colour |
|---|---|---|---|---|
| A | Flat coupons; post tail-down; cap top-down | None | **Brim** (keeps the slim post upright) | Any |
| B | Baffle face down | None | Skirt | Any (hidden) |
| C | **Front face down**, so the face and the thin window come out smooth and exact | None | Skirt | Matte black |
| D | Posts tail-down, caps top-down, clips flat | None | **Brim** | Black (or brass-look) |
| E | Front face down (U-channel open upward) | None | Skirt | Black |

- **No carbon-fibre, metal-filled, glitter or conductive filament** for the platter, skins, post,
  cap, clip, carrier or jig. Plain PLA or PETG only. PETG is a little better for the cap's flexing
  fingers.
- On a glass bed the platter's front comes out glossy. For a matte look, scuff it evenly with
  600-grit, or print on a textured plate if the library has one.
- The thin window is the first ~7 layers of the platter, so the skin thickness depends on the
  first layer. Check that the 1.5 mm skin coupon measures 1.4–1.6 mm. If not, ask staff about the
  first-layer setting.

## Week-1 tests (plate A)

1. **Post-fit ladder.** Push each pin into the centre hole of a real disc. Choose the **largest
   pin that slides through with no force and no wobble**. Put its **label value** (the CAD size,
   not a caliper reading) into `post_pin_d`. If even 2.6 is tight, measure the hole again and tell
   the agent.
2. **Snap sample.** Push the post into the Ø24 platter sample from the front, so its flange drops
   into the counterbore. Snap the clip onto the groove behind it, mouth first. Put a real disc on
   the post and press the cap on. The cap should **click on**, hold the disc when you tilt the
   sample upright and shake gently, and **pull off with fingertips**. If it's too stiff or too
   loose, report it: the bead interference is one number in `lib.scad` (`rbd` in `cap_front_view`).
   If the post is loose in its socket, lower `fit`.
3. **NFC skins and stack-up jig (the real Gate A).** The jig reproduces the cabinet's distance
   from the board to the skin: baffle (9) + carrier (3.5) + standoff (6) = **18.5 mm**, so the tag
   sits about **20 mm from the antenna**. The bench test only proved direct contact. Lay the HAT
   antenna-up, centre the jig on the coil, lay a skin square on the pillars, then a disc
   sticker-down. Run `record-console nfc-test` at 0/90/180/270° for each skin (see
   [`docs/HARDWARE_TESTS.md`](../../docs/HARDWARE_TESTS.md)). Then add the final cap. Use the thinner
   skin that passes; it goes in `skin_t`. **If neither passes at 18.5 mm, stop.** The carrier
   standoff or the baffle window has to change before wood is cut. See Open issues.
4. **HAT check.** Lay it on the HAT's antenna face with `TOP` up and line up the four holes (poke
   M2.5 screws through). The crosshair should sit on the centre of the coil. If it's off, measure
   the real offset and correct `hat_ant_c` and `hat_holes` **before printing plate B**.

## Assembly notes

- **Platter.** Insert the post from the front, then clip it at the back. Hold the platter on the
  baffle with 3 × #4 × ⅜″ flat-head screws on a 45 mm circle at 12, 4 and 8 o'clock. Pilot
  positions are on the drilling template. The heads sit flush under the disc, 16 mm outside the
  tag's sweep. If Gate A shows any effect from the screws, swap them for nylon. To replace a post,
  take the platter off and pop the clip.
- **Reader carrier.** Fix 4 nylon M2.5 female standoffs to the carrier with nylon screws from the
  flat (baffle) side; the heads sink into counterbores. Then fix the HAT to the standoffs from
  behind. Pencil the window centre lines on the baffle's rear and line up the carrier's four V
  notches with them. Drive 4 #4 pan-head screws through the slots, which give ±2 mm in x and y.
  Tune with a real disc reading before the final tightening. The 40-pin header faces the back, so
  the wires plug in from the service side.
- **Grille frames.** Glue the pegs into the blind holes on the back. Stretch the cloth over the
  chamfered front and glue it to the back of the outer wall. The rear reliefs clear the flange
  corners. The frame stands 11 mm proud: flange 3 + surround 3 + 5 mm clearance.

## Templates: printing and cutting

- **Always check scale first.** On paper the ruler must read 100 mm and the square 20 mm. Print at
  **100 % / Actual size**, never "Fit to page". In Cricut Design Space, upload the SVG and select
  the 20 mm square: W and H should read 20 mm (0.787 in). If they don't, resize the whole group
  until they do.
- In Design Space, set red to **Cut**, blue to **Score** (needs a scoring stylus or wheel) and black
  to **Draw** (pen) or hide it. Hide the grey layer.
- **Centre labels.** These are blank: add the artwork in Design Space, then **Print Then Cut** on
  matte sticker paper. The 14 circles fit the 6.75 × 9.25 in Print Then Cut area. The cap (Ø16)
  covers the middle of each label, so keep text outside a Ø18 circle.
- **Sleeve.** Cut and score on 250–300 gsm card; two fit on a 12 × 12 sheet if you rotate one.
  Fold the 6 mm flap inward, fold the back over the front on the bottom score, and glue the flap to
  the inside of the front. The pocket is about 109.5 × 115.5 mm for the Ø105 disc. If your card is
  thick, the agent can regenerate a 117–118 mm version.
- **Grille cloth.** Cutting knit needs a Cricut Maker with a rotary blade and a fabric mat.
  Otherwise print the PDF, pin it to the cloth and cut with sharp scissors.
- **Front panel drilling template.** Print the full-size PDF on 11 × 17 or A3, or the two-page
  Letter version: overlap the pages until the circled crosses coincide, then tape. Or cut it on a
  12 × 12 mat, where the cut lines make a stencil. Line the outline up with the edges of the
  **loose baffle panel** before assembly, tape it, centre-punch every crosshair, then drill.
  Speakers: 3″ hole saw (dashed Ø76.2), then sand to the red Ø77.5. Window: Ø6 holes inside the
  corners, then saw between them. The coordinates are BUILD.md Rev A (see Open issues).

## Open issues and risks

1. **Reader size and position.** The HAT outline (85 × 56 or 65 × 56.5?) and especially the
   antenna-coil centre are unmeasured. With the defaults the carrier spans cabinet y ≈ 51–113,
   1 mm above the pod roofs at y = 114. Measure before plate B, and tell the hardware agent the
   real outline.
2. **Read distance.** The production stack puts the tag about 20 mm from the antenna: skin 1.5 +
   baffle 9 + carrier 3.5 + standoff 6. Bench results so far are at direct contact. The plate-A jig
   tests this exact distance. If it fails, the options are: shorter standoffs (if the components
   allow); a baffle window big enough for the whole board to sit in it, behind the skin (cabinet
   change); or a thinner baffle locally.
3. **Template coordinates are Rev A.** They will move if the plywood-thickness redesign changes
   `wall_t`, the window or the speaker centres. Regenerate the templates after the hardware agent
   updates BUILD.md (edit `measurements.scad` and run `tools/make_templates.py`).
4. **Grille frames** depend on driver flange, gasket and surround measurements that aren't
   available yet. The ring opening (Ø80) must clear the real surround.
5. **Print times** are slicer estimates, not Cura's. Plate E is the only one close to the limit.

## Regenerating

```bash
brew install --cask openscad@snapshot   # the plain "openscad" cask is disabled (Gatekeeper)
```

```bash
hardware/print/tools/build.sh
```

```bash
uv run --no-project --python 3.12 --with trimesh --with numpy --with networkx --with scipy hardware/print/tools/check_stl.py
```

```bash
uv run --no-project --python 3.12 --with reportlab hardware/print/tools/make_templates.py
```

```bash
hardware/print/tools/estimate_times.sh   # needs: brew install --cask prusaslicer
```
