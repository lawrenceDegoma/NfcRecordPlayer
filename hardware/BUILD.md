# Walnut record console · shop guide

![Cabinet and service layout](cabinet.png)

A tabletop case in satin walnut with a charcoal baffle, two cloth grilles and one small brushed-brass knob. Use straight-grain veneer running up the sides and across the top. Carry the walnut over the visible ply edges and ease them by hand. Use the same charcoal for the platter rim and the grille frames. The open lower shelf shows two sleeve covers face-on. A single diffused warm-white light above the knob provides the status indication.

**Build basis.** This detailing revision uses the Rev A envelope, PC83-4 drivers and electrical interfaces. It moves the two driver centers 4 mm outward, uses the divider as the floor of the pods, and extends the divider to the rear edge. Use the dimensions below for this version. The [editable OpenSCAD assembly](cabinet.scad) shows the shell, chambers, feature locations and rear cover. Set `open_back=false` to close it. The illustration shows finish intent. Final hole patterns, service reach, temperature and NFC range require the purchased components and a scrap mock-up.

## Cut list and layout

Dimensions in mm. Face coordinates are from the **outer upper-left corner as seen from the front**, with depth measured inward from the front. Transfer rear features using the same datum or mirror the layout when looking at the outside of the back. Body 280 W × 370 H × 160 D. Allow another 13 mm in front for the knob, 5 mm under the cabinet for feet, and at least 30 mm behind for air and additional room for the DC plug and its cable bend.

| Piece | Count | Finished size | Construction |
|---|---:|---|---|
| Top and base | 2 | 280 × 160 × 9 | Cap the side ends |
| Sides | 2 | 352 × 160 × 9 | Between top and base |
| Upper baffle | 1 | 262 × 212 × 9 | Flush face, begins at y=9 |
| Divider | 1 | 262 × 160 × 9 | Top at y=221 |
| Lower back | 1 | 262 × 131 × 6 | Glued, flush rear |
| Service cover | 1 | 261 × 211 × 6 | Center in 262 × 212 opening, 0.5 reveal all around |
| Pod roofs | 2 | 121 wide × 140 deep × 6 | Top at y=114, front at z=9 |
| Pod inner cheeks | 2 | 101 high × 134 deep × 6 | Start at x=124 and 150, y=120, z=9 |
| Pod back caps | 2 | 121 wide × 101 high × 6 | Start at z=143, directly behind cheeks |
| Electronics sled | 1 | 146 × 64 × 3 | Horizontal, rear edge at z=138, top at y=85 |
| Feet, shelf and cleats | 1 set | 4 feet, 4-high front lip, 2 removable 8° backstops | Leave at least 123 clear above felt and lip. Fit backstops to sleeves |
| Service fasteners | 3 | M3 machine screws and threaded inserts | Two 20 × 20 hardwood corner blocks and one 18-wide lower block in center channel. Bore inserts to maker's spec |

Measure actual ply and allow for veneer before crosscutting. The schedule assumes **finished** wall thicknesses of 9 and 6. Mill a test stack or adjust inner panels from the assembled sides. Glue square butt joints with PVA. Use the baffle, divider and fixed lower back to square the case. Leave wood bare at glue lines. If buying sheets, one 610 × 910 panel in each thickness covers the cuts with saw kerfs. A small 3 mm offcut suffices for the sled.

**Speaker detail.** Mark centers (64,167) and (216,167). Trial-bore a scrap circle near Ø77, then fit the actual basket and transfer the flange holes. The seller lists a 3.05-inch cutout, about 77.5 mm. Mount each driver from the front onto closed-cell gasket tape and captive nuts. Provide two detachable Ø104 cloth-covered frames with hidden grille pegs in the free space beside the straight flange edges. Use split rear reliefs or spacer feet to clear the four flange corners. Keep taut cloth at least 5 mm in front of the resting surround and check excursion. Each grille clears the divider by 2 mm and the platter by about 3 mm. Test all three at full size before covering the frames. [Driver drawing](https://www.parts-express.com/pedocs/specs/295-154--dayton-audio-pc83-4-specifications.pdf)

**Acoustic volume.** Each chamber shares the face, divider and outside wall. Left air space spans x=9–124, right x=156–271. Both run y=120–221 and z=9–143. Each encloses 115 × 101 × 134 = **1.556 L gross**. The 1.42 L target leaves 136 mL for basket, magnet, gaskets and internal fittings. Measure or model the actual displacement behind the baffle before gluing the cap. The allowable displacement for 1.30–1.50 L net is approximately 56–256 mL. To tune volume, shifting the back cap 1 mm changes volume by 11.6 mL. Moving it forward requires shortening the cheek and roof. Preserve the rear cover clearance if moving it back. The driver's published swept volume describes cone travel and cannot be used as the installed basket displacement. Glue and seal every pod seam and speaker-wire penetration. Fix a thin felt pad to a wall clear of the cone and basket vents. [Sealed-box recommendation](https://www.parts-express.com/Dayton-Audio-PC83-4-3-Full-Range-Poly-Cone-Driver-295-154)

**Platter and controls.** Center the Ø118 platter at (140,82). Route a nominal 60 × 60 window centered behind it. Cover with a single 1.5–2 mm nonmetallic platter skin. Offset the board as needed to put its antenna over the tag path. Keep its lower edge and header clear of the pod roofs at y=114. Mount the carrier on nylon spacers with removable screws. Start with a replaceable printed post matched to the measured disc hole and a finger-removable all-plastic snap cap. This avoids a loose magnet and allows NFC testing with the finished retention hardware. Fix the platter with countersunk screws hidden under the record, outside the antenna sweep. Mount the encoder at (140,190) and the LED at (140,173). The clear center channel is 20 mm wide. Test the **bare encoder**, nut, anti-rotation tab, solder joints, plug and shaft protrusion in a 9 mm coupon. Locally counterbore for the threaded bushing. Run its harness up the channel. A full encoder breakout may exceed that width. Omit the decorative arm for this face layout.

## Cooling and repair access

The rear door covers the electronics. The pod caps stay sealed when it opens. Route six round-ended slots in each of two banks. Each slot is 38 × 4 overall. Centers x=62,111,160 and y=94,102 for intake, y=21,29 for exhaust. Clamp a backer and cut multiple shallow passes with a slot jig. Each bank has about **8.9 cm²** of opening before mesh. Bond open-weave mesh only along its perimeter. With 70% open mesh that leaves about 6.2 cm² per bank. Leave the space between banks open around and beneath the sled. Keep the supply brick outside. Add two 30 mm rear bumpers if wall placement is likely.

Glue upper door blocks to the lid/side corners, lower block to the divider at the rear of the center channel. Set all block faces at z=154. Door screw centers (19,19), (261,19), (140,210). Use thin felt dots on lower outside corners to suppress chatter. Install Pi and amp on standoffs on the sled, SD socket toward accessible rear edge, headers and speaker terminals accessible from above. Attach the sled with two machine screws into raised blocks glued to the left pod roof. Keep penetrations out of that roof. Leave open space around the Pi antenna. Put the DC jack and switch on the door in the upper-right area of the **front datum**, clear of slots and board plugs. Size openings to the purchased parts. Use a strain-relieved keyed two-pole disconnect and wire loop long enough to set the door down. Clip the loop away from the vents. Label L/R, NFC, knob, LED and 5 V at both ends.

To service, shut down with the knob, wait for shutdown, switch off and unplug the brick. Undo three screws, support and disconnect the door, unplug the labelled harnesses, then unscrew the sled. The reader is accessible from the upper bay after the sled comes out. Drivers come out through the front after pulling the grille. Dry-run those operations with a screwdriver and the SD card before glue-up.

## Purchase list and budget

Check the [hardware inventory](INVENTORY.md) before ordering. The estimates below cover the whole build.

US dollars, planning quantities for one console and 14 finished records. Listed prices are retailer examples checked December 1, 2026. Other entries are shopping allowances including ordinary pack overage. Confirm stock, actual material thickness and delivered price before ordering.

| Buy | Quantity / source | Line budget |
|---|---|---:|
| 9 and 6 mm Baltic birch; small scrap of 3 mm and hardwood blocks | 1 project panel each; hardwood yard or [Woodcraft](https://www.woodcraft.com/) | $40–70 |
| Walnut veneer and matching edge strip | At least 0.35 m² face veneer plus trim; local veneer offcut or [Rockler walnut PSA sheet](https://www.rockler.com/psa-pressure-sensitive-veneer-new-sizes-24-inch-x-96-inch). Buy balanced stock or veneer both faces before assembly; allow extra for backing | $25–100 |
| Charcoal paint, satin waterborne clear, PVA, abrasives | Sample pot and small cans; hardware store | $20–40 |
| Speaker knit, shallow grille frames/pegs, felt, gasket, mesh | 2 grille sets and offcuts; Parts Express/fabric shop | $15–30 |
| Inserts, screws, board standoffs, feet, bumpers and clips | 1 assortment; hardware store / DigiKey | $12–25 |
| PETG platter, push cap, spindle and reader carrier | 1 set plus scrap coupons; local library/makerspace | $8–20 |
| Two Dayton PC83-4 4 Ω drivers | 2 × $15.49 example, [Parts Express 295-154](https://www.parts-express.com/Dayton-Audio-PC83-4-3-Full-Range-Poly-Cone-Driver-295-154) | $31 |
| Stereo I²S amp, dual MAX98357A | 1 × $9.95, [Adafruit 6513](https://www.adafruit.com/product/6513) | $10 |
| Zero 2 W with header and 32–64 GB microSD | 1 each, [Pi authorized reseller directory](https://www.raspberrypi.com/products/raspberry-pi-zero-2-w/) or local Micro Center | $28–45 |
| PN532 with breakout SPI pins | 1. [Adafruit 364](https://www.adafruit.com/product/364) was listed at $39.95 and out of stock. [Waveshare 16958](https://www.waveshare.com/product/pn532-nfc-hat.htm) listed at $17.99. For Waveshare use wired SPI pins with configured CS, check DIP selection, 3.3 V levels and firmware handshake on bench before making carrier | $18–40 |
| Regulated 5 V/5 A external brick and US IEC mains cord | 1 set, [Mean Well GST40A05-P1J](https://www.newark.com/mean-well/gst40a05-p1j/adaptor-ac-dc-5v-5a/dp/44AC5167) or search part 1866-2138-ND at DigiKey. Original Pololu 1462 is discontinued | $25–40 |
| Rated 5.5 × 2.1 jack, DC switch, two inline fuse holders/fuses, micro-USB power pigtail, wire and keyed plugs | 1 harness; DigiKey / electronics shop. Specify ≥5 A DC rating on shared feed components | $18–35 |
| EC11 with push switch, matching 20 mm knob, warm diffused LED and resistor | 1 set, DigiKey / Adafruit | $7–18 |
| 25 mm NTAG213 stickers and decorative 105 mm discs | 20 stickers from an NFC supplier; two [12-packs of blanks](https://www.lowes.com/pd/Unique-Bargains-12Pcs-Blank-Vinyl-Records-4-Inch-Fake-Record-Vintage-Decoration-PVC-Plain-Faux-Retro-for-Home-Studio-Room-Wall/8210797) | $38–58 |
| Labels and 250–300 gsm cardstock | 14 sleeves plus setup sheets; local print shop | $10–25 |

Cabinet, finish and printed hardware **$120–285** (first six rows). Electronics and controls **$137–219**. Records and sleeves **$48–83**. **Complete materials $305–587**, excluding sales tax, shipping, tools, outsourced cabinet labor and music. Rough working budget **$430** when buying small packs. Veneer offcuts and shared shop supplies make the largest difference. Shop tools assumed: saw with guide, drill, jigsaw or router with circle/slot jig, clamps, square, calipers, sandpaper, soldering iron, crimper and multimeter.

## Build order

1. **Bench the actual kit.** Wire to the [project pin map](../docs/HARDWARE_DESIGN.md) and [wiring diagram](../docs/WIRING_DIAGRAM.svg). With power disconnected verify polarity and no short between supply rails. Route external center-positive 5 V through the rated jack and switch, then two fused positive branches to Pi micro-USB power input and amp VIN, with common returns. Start with short 18–20 AWG supply leads and size each branch fuse to its measured load and the lowest current rating in that branch, including the pigtail. Keep mains in the listed external brick. Wire each driver across its own L+/L− or R+/R− pair. Both minus terminals are driven. Test speaker channels, knob and NFC together.
2. **Prove the fit on scraps.** Make a full-size cardboard face and two side walls. Fit a real sleeved stack, grasp the knob, press it and remove the cap with the case on its feet. Mark the driver flange, clips, spade terminals, reader coil, connectors, mesh and vent banks. Test all four disc orientations with the real skin, cap and nearby speakers. Move the carrier or adjust retention now. Never laser-cut PVC.
3. **Machine and finish the wood.** Break down slightly oversize, book-match the visible grain, bond veneer per its adhesive instructions and trim square to finished dimensions. Bore openings with a backer. Dry assemble, compare diagonals and rehearse repairs. Sand to 180–220 grit, ease exposed edges without sanding through veneer. Mask joints. Paint baffle and grille edges charcoal, apply two or three thin satin clear coats to a sample and then the exterior per finish label. Allow full cure before installing cloth or electronics.
4. **Assemble the chambers.** Glue top, sides, base, baffle and divider square. Fit the cheeks, roofs and caps against the shared walls. Install captive driver nuts before closing pods. Pass a dedicated paired wire through each roof and seal around it. Keep spade disconnects at the driver and a labelled plug at the amp. After cure, gasket and mount drivers, fit cloth grilles and check for leaks and rattles at moderate listening level.
5. **Finish the service bay and shelf.** Fit door blocks, sled supports and mesh. Mount the reader, encoder, LED and electronics. Secure cables clear of sharp edges, antenna, vents and speaker baskets. Install feet near the four corners. Add felt and shallow front lip, then fit the two backstops to the actual sleeves. Make the rear DC and shutdown labels readable in normal room light.
6. **Accept the assembled gift.** Run at least an hour with the door closed, actual wall clearance and the loudest intended volume. Record ambient, Pi temperature trend and throttling/undervoltage flags at start and finish. Require temperature to plateau with margin below throttling (design goal under 70 °C at intended room temperature), no new voltage/thermal flags, no audible buzz and stable NFC. If hot, clear the cable path, raise sled clearance or enlarge rear vent banks and repeat. Load all sleeves, press the knob and tug the puck gently to check for rocking or tipping. Verify 14 records at four angles, no reads from the shelf, silent standby, cold start offline and graceful shutdown. Record results in the [hardware test log](../docs/HARDWARE_TESTS.md). Verify a driver and the sled can be removed and reinstalled without disturbing the finish.
