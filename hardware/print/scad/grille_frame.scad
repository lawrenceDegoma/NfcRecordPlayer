// Optional grille frame, Ø104, printed FRONT FACE DOWN. Print two.
// Uses from measurements.scad: drv_flange, drv_flange_t, drv_surround_h,
// grille_peg_d. grille_id in lib.scad must stay >= the surround diameter.
include <measurements.scad>
include <lib.scad>
grille_frame();
