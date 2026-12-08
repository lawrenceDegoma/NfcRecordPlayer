// Platter, Ø118, printed FRONT FACE DOWN (no supports).
// Uses from measurements.scad: skin_t, tag_d, tag_offset, wood_screw_d,
// wood_head_d, post_pin_d (via the post socket), fit.
// The thin NFC window is a rear pocket of radius tag_sweep_r + 2 (30.5)
// leaving skin_t of plastic in front of the antenna. The post goes in from
// the front and is held by a clip behind the centre boss. Three hidden
// countersunk #4 screws on r = 45 sit under the disc and clear of the window.
include <measurements.scad>
include <lib.scad>
platter();
