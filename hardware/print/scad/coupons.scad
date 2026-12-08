// Week-1 test coupons. part = one of:
//   "ladder"  post-fit ladder, pins 2.6–3.4 in 0.1 steps, labelled
//   "skin15"  NFC skin square 40 x 40 x 1.5
//   "skin20"  NFC skin square 40 x 40 x 2.0
//   "hat"     HAT hole-spacing / antenna-centre check piece
//   "jig"     stack-up jig: board-to-skin distance of the real cabinet
//   "sample"  snap-cap fit sample: mini platter centre (same socket)
// Uses from measurements.scad: disc_t, hat_*, baffle_t, standoff_l.
include <measurements.scad>
include <lib.scad>
part = "ladder";
if (part == "ladder") post_fit_ladder();
if (part == "skin15") nfc_skin(1.5, "1.5");
if (part == "skin20") nfc_skin(2.0, "2.0");
if (part == "hat")    hat_check();
if (part == "jig")    stack_jig();
if (part == "sample") platter_sample();
