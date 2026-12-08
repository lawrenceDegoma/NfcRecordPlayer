// Plate-ready layouts: one library "print" each. plate = "A".."E".
//   A  week 1  test coupons + snap sample (post, cap, clip, platter centre)
//   B  week 1  reader carrier + spare clips
//   C  week 2  platter
//   D  week 2  final post + cap set with spares
//   E  week 3  two grille frames (optional)
// All parts sit on z = 0 in print orientation. Keep within bed_x x bed_y.
include <measurements.scad>
include <lib.scad>
plate = "A";

if (plate == "A") {
    translate([-35, 62, 0]) post_fit_ladder();
    translate([-68, 16, 0]) nfc_skin(1.5, "1.5");
    translate([-24, 16, 0]) nfc_skin(2.0, "2.0");
    translate([38, -42, 0]) hat_check();
    translate([-55, -45, 0]) stack_jig();
    // snap sample: platter centre, post, cap, clip
    translate([30, 22, 0]) platter_sample();
    translate([55, 22, 0]) post();
    translate([30, 46, 0]) cap();
    translate([55, 42, 0]) clip();
}
if (plate == "B") {
    reader_carrier();
    for (i=[0,1]) translate([-10 + 20*i, -50, 0]) clip();
}
if (plate == "C") platter();
if (plate == "D") {
    for (i=[0,1]) translate([-12 + 24*i, 10, 0]) post();
    for (i=[0,1]) translate([-12 + 24*i, -12, 0]) cap();
    for (i=[0,1,2]) translate([-16 + 16*i, 30, 0]) clip();
}
if (plate == "E") {
    // diagonal so two Ø104 frames fit a 215 x 190 bed
    translate([-50,  36, 0]) grille_frame();
    translate([ 50, -36, 0]) grille_frame();
}
