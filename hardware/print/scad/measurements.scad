// =====================================================================
//  MEASUREMENTS — the single place to enter real, measured values.
//  Every part file includes this file first. Lines marked // MEASURE hold
//  a spec or seller default, NOT a measured value. Replace each one with
//  a caliper reading before printing the part that uses it, then re-run
//  ../tools/build.sh. Units: millimetres.
//
//  PLACEHOLDER marks a value that is not even a spec number: it is a
//  layout guess so the model renders. It MUST be measured.
// =====================================================================

// ---------- Faux-vinyl disc (4-inch PVC blank) ----------
disc_d        = 105;   // MEASURE outer diameter (listing: 4 in / ~105)
disc_t        = 1.9;   // MEASURE thickness next to the centre hole
disc_hole_d   = 3.0;   // MEASURE centre hole (listing: ~3)
disc_label_d  = 44;    // MEASURE flat label area on the front face

// ---------- NFC sticker on the disc back ----------
tag_d         = 25;    // MEASURE sticker diameter (NTAG213, 25 mm)
tag_t         = 0.4;   // MEASURE sticker thickness incl. adhesive
tag_offset    = 16;    // decided: sticker centre from disc centre
tag_sweep_r   = tag_offset + tag_d/2;   // 28.5: radius the tag can reach

// ---------- Result of the week-1 post-fit ladder ----------
// Set this to the LABEL of the ladder pin that slides through a real disc
// hole freely without wobble (the CAD value, not a caliper reading).
post_pin_d    = 2.8;   // SET FROM LADDER (design note: 2.8–2.9)

// ---------- Result of the week-1 NFC skin test ----------
skin_t        = 1.5;   // SET FROM SKIN TEST: 1.5 or 2.0 (thinner = better read)

// ---------- Cabinet (from hardware/BUILD.md, Rev A) ----------
baffle_t      = 9;     // MEASURE finished baffle thickness (plywood redesign may change this)
wall_t        = 9;     // MEASURE side/top thickness: offset from outer datum to baffle edge
window_w      = 60;    // NFC window in the baffle, square (BUILD.md / cabinet.scad)

// ---------- Waveshare PN532 NFC HAT ----------
// Board frame: hold the board ANTENNA FACE TOWARD YOU in its mounted
// orientation (the face that will point at the baffle). Origin = lower-left
// corner of the PCB. x to the right, y up.
hat_l         = 85;    // MEASURE PCB length (resellers list 85 x 56; the brief said ~65 x 56.5)
hat_w         = 56;    // MEASURE PCB width
hat_t         = 1.6;   // MEASURE PCB thickness
hat_hole_d    = 2.75;  // MEASURE mounting-hole diameter (M2.5 clearance)
// Mounting-hole centres. Default = Raspberry Pi HAT pattern 58 x 49, 3.5 from
// the corner. VERIFY on the real board.
hat_holes     = [[3.5,3.5],[61.5,3.5],[3.5,52.5],[61.5,52.5]];   // MEASURE
// Centre of the antenna coil in the same frame. PLACEHOLDER.
hat_ant_c     = [62, 28];  // MEASURE (PLACEHOLDER)
hat_ant_size  = 40;        // MEASURE coil outer size, square (PLACEHOLDER, drawing only)
// Tallest component on the antenna face outside the 60 x 60 window
// (jumper headers, DIP switch). Sets how far the board stands off the baffle.
hat_front_clear = 6;       // MEASURE

// ---------- Fasteners from the kits ----------
standoff_l    = 6;     // MEASURE nylon M2.5 standoff body length (female-female)
m25_clear_d   = 2.9;   // M2.5 screw clearance hole
m25_head_d    = 4.6;   // MEASURE nylon M2.5 screw head diameter
m25_head_h    = 1.8;   // MEASURE nylon M2.5 screw head height
wood_screw_d  = 2.9;   // MEASURE #4 wood-screw shank (platter and carrier)
wood_head_d   = 6.0;   // MEASURE #4 countersunk / pan head diameter

// ---------- Speaker (Dayton PC83-4) for the optional grille frames ----------
drv_flange    = 83;    // MEASURE flange across the flats (square)
drv_flange_t  = 3.0;   // MEASURE flange thickness proud of the baffle incl. gasket
drv_surround_h= 3.0;   // MEASURE surround/dust-cap rise above the flange
grille_peg_d  = 5.0;   // MEASURE grille-peg shank hole in the frame

// ---------- Printer (library Ultimaker) ----------
bed_x         = 215;   // MEASURE / ask: smallest Ultimaker bed in use (UM3 215 x 215, S3 230 x 190)
bed_y         = 190;   // MEASURE / ask

// ---------- Print fit allowances (tune after the coupon plate) ----------
fit           = 0.15;  // radial clearance for sliding fits
$fn           = 96;
