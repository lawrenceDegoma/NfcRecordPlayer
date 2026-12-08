// Centre post, snap cap and retaining clip. All plastic, no magnets.
// Uses from measurements.scad: post_pin_d (SET FROM LADDER), disc_t, fit.
// part = "post" | "cap" | "clip" | "set" (all three, spaced for one print)
include <measurements.scad>
include <lib.scad>
part = "set";
if (part == "post") post();
if (part == "cap")  cap();
if (part == "clip") clip();
if (part == "set") { post(); translate([14,0,0]) cap(); translate([0,14,0]) clip(); }
