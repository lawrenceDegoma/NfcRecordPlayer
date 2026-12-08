// Reader carrier for the Waveshare PN532 NFC HAT, printed baffle-side down.
// Uses from measurements.scad: hat_l, hat_w, hat_holes, hat_ant_c,
// hat_front_clear, standoff_l, m25_*, wood_screw_d.
// The antenna centre is the origin, so the carrier centres the coil on the
// platter axis. Board mounts on four nylon M2.5 standoffs; the carrier
// screws to the baffle's rear face through four slots (+/-2 mm adjustment).
// DO NOT PRINT until hat_holes and hat_ant_c are measured (check with the
// hat_check coupon from plate A).
include <measurements.scad>
include <lib.scad>
reader_carrier();
