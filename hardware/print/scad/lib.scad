// Shared part modules for the NFC record console printed parts.
// Include AFTER measurements.scad. No top-level geometry here.
//
// Every module returns its part in PRINT orientation: flat face on z = 0,
// centred on the origin in x/y. "Front view" below means looking at the
// cabinet from the front: x right, y up, z toward the viewer.

// ---------------------------------------------------------------------
// Design constants (derived; change only with a reason)
// ---------------------------------------------------------------------
platter_d      = 118;    // BUILD.md
platter_t      = 4.5;    // nominal thickness (spec 4–5)
platter_chamfer= 0.8;    // front edge
pocket_r       = tag_sweep_r + 2;   // thin-window radius on the rear (30.5)
boss_r         = 7;      // solid centre boss that holds the post
screw_r        = 45;     // platter screw circle: heads hidden under the Ø105 disc, 7.5 mm clear of the window corners
screw_angles   = [90, 210, 330];
groove_rings   = [54.5, 56.5];      // decorative rings visible outside the disc

post_shank_d   = 4.0;    // goes through the platter boss
post_flange_d  = 6.5;    // stays inside the sticker's inner edge (r 3.5)
post_flange_h  = 1.5;
cb_depth       = 1.0;    // counterbore; flange stands 0.5 proud = disc spacer
clip_t         = 1.2;
clip_groove_d  = 3.2;
clip_od        = 9;
pin_locate_l   = disc_t + 0.3;
pin_groove_l   = 1.0;
pin_groove_d   = post_pin_d - 0.6;
pin_head_l     = 1.4;
tail_l         = 1.0;

cap_d          = 16;
cap_h          = 6;
cap_hub_d      = 5.0;
cap_relief_r   = 3.7;
cap_finger_l   = 4.5;

carrier_t      = 3.5;
carrier_rim    = 3;      // beyond the PCB on the long edges
carrier_ear    = 13;     // beyond the PCB on the short edges (screw slots)
carrier_inset  = 2;      // opening is the PCB outline minus this
slot_travel    = 2;      // +/- adjustment in each screw slot

grille_od      = 104;    // BUILD.md
grille_id      = 80;     // MEASURE against the real cone/surround (keep >= surround OD)
grille_depth   = drv_flange_t + drv_surround_h + 5;   // cloth >= 5 mm ahead of surround
grille_face_t  = 2;
grille_peg_r   = (drv_flange/2 + 1 + grille_od/2) / 2;

stack_gap      = baffle_t + carrier_t + standoff_l;   // board front face to skin rear face

font = "Liberation Sans:style=Bold";

echo(str("CHECK carrier standoff: board front face sits ", carrier_t + standoff_l,
         " mm behind the baffle; tallest front component (hat_front_clear) = ", hat_front_clear));
assert(standoff_l >= hat_front_clear || carrier_t + standoff_l >= hat_front_clear + 0.5,
       "Standoffs too short for the components on the antenna face");
echo(str("CHECK tag-to-antenna gap in the cabinet ~ ", skin_t + stack_gap, " mm (skin + baffle + carrier + standoff)"));

// ---------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------
module label(txt, size, h, halign="center", valign="center") {
    linear_extrude(h) text(txt, size=size, font=font, halign=halign, valign=valign);
}
module rounded_rect(size, r) {
    offset(r) offset(-r) square(size, center=true);
}
module slot2d(len, w, horizontal=true) {
    hull() for (s=[-1,1]) translate(horizontal ? [s*len/2,0] : [0,s*len/2]) circle(d=w);
}

// ---------------------------------------------------------------------
// Platter (front view: rear face z=0, front face z=platter_t).
// Printed FRONT FACE DOWN so the face and the thin window are smooth and
// the window thickness is set by whole bottom layers.
// ---------------------------------------------------------------------
module platter_socket(t) {
    // through hole for the post shank + front counterbore for its flange
    translate([0,0,-1]) cylinder(d=post_shank_d + 2*fit, h=t+2);
    translate([0,0,t-cb_depth]) cylinder(d=post_flange_d + 2*fit, h=cb_depth+1);
}

module platter_front_view() {
    T = platter_t;
    difference() {
        rotate_extrude($fn=192) polygon([[0,0],[platter_d/2,0],[platter_d/2,T-platter_chamfer],
                                         [platter_d/2-platter_chamfer,T],[0,T]]);
        // thin NFC window: rear pocket, leaving skin_t at the front
        difference() {
            translate([0,0,-1]) cylinder(r=pocket_r, h=1 + T - skin_t, $fn=192);
            translate([0,0,-2]) cylinder(r=boss_r, h=T+4);
        }
        platter_socket(T);
        // hidden countersunk screws (90 deg), under the disc, outside the window
        for (a=screw_angles) rotate(a) translate([screw_r,0,0]) {
            translate([0,0,-1]) cylinder(d=wood_screw_d + 0.4, h=T+2, $fn=32);
            cs = wood_head_d/2 + 0.3;
            translate([0,0,T - cs + 0.01]) cylinder(r1=0, r2=cs, h=cs, $fn=48);
            translate([0,0,T]) cylinder(r=cs, h=1, $fn=48);
        }
        // decorative concentric rings, visible between disc and rim
        for (r=groove_rings) translate([0,0,T-0.4])
            difference() { cylinder(r=r+0.3, h=1, $fn=192); translate([0,0,-1]) cylinder(r=r-0.3, h=3, $fn=192); }
    }
}
module platter() { translate([0,0,platter_t]) rotate([0,180,0]) platter_front_view(); }

// Small piece of the platter centre for the coupon plate (same socket).
module platter_sample_front_view() {
    difference() { cylinder(d=24, h=platter_t); platter_socket(platter_t); }
}
module platter_sample() { translate([0,0,platter_t]) rotate([0,180,0]) platter_sample_front_view(); }

// ---------------------------------------------------------------------
// Centre post (front view: z=0 at the platter front face).
// Inserted from the front; held by a printed clip behind the boss.
// ---------------------------------------------------------------------
post_bottom = -(platter_t + 0.05 + clip_t + 0.1 + tail_l);
module post_front_view() {
    T = platter_t;
    gz0 = -T - 0.05 - (clip_t + 0.1);       // clip groove spans gz0 .. -T-0.05
    pin_z0 = -cb_depth + post_flange_h;      // = 0.5 proud of the face
    difference() {
        union() {
            // shank with chamfered tail
            translate([0,0,post_bottom]) cylinder(d1=post_shank_d-0.8, d2=post_shank_d, h=0.4, $fn=48);
            translate([0,0,post_bottom+0.4]) cylinder(d=post_shank_d, h=-cb_depth - post_bottom - 0.4, $fn=48);
            // flange: 1.0 sits in the counterbore, 0.5 spaces the disc off the face
            translate([0,0,-cb_depth]) cylinder(d=post_flange_d, h=post_flange_h, $fn=64);
            // locating pin + snap groove + head
            pl = pin_locate_l + pin_groove_l + pin_head_l;
            translate([0,0,pin_z0]) rotate_extrude($fn=48) polygon([
                [0,0],[post_pin_d/2,0],
                [post_pin_d/2, pin_locate_l],
                [pin_groove_d/2, pin_locate_l],
                [pin_groove_d/2, pin_locate_l + pin_groove_l],
                [post_pin_d/2, pin_locate_l + pin_groove_l],
                [post_pin_d/2, pl - 0.35],
                [post_pin_d/2 - 0.35, pl],
                [0, pl]]);
        }
        // clip groove behind the boss
        translate([0,0,gz0]) difference() {
            cylinder(d=post_shank_d+1, h=clip_t+0.1, $fn=48);
            translate([0,0,-1]) cylinder(d=clip_groove_d, h=clip_t+2, $fn=48);
        }
    }
}
module post() { translate([0,0,-post_bottom]) post_front_view(); }   // printed tail down

// ---------------------------------------------------------------------
// Snap cap (front view: z=0 on the disc label, z=cap_h outward).
// All plastic. Three flexing fingers grip the post head groove.
// Printed TOP DOWN (flat chamfered top on the bed, fingers point up).
// ---------------------------------------------------------------------
module cap_front_view() {
    rb  = post_pin_d/2 + 0.08;    // bore
    rbd = post_pin_d/2 - 0.12;    // bead: 0.12 interference with the head per side
    z_g = 0.3;                    // post groove starts 0.3 above the disc face
    difference() {
        rotate_extrude($fn=96) polygon([[0,0],[cap_d/2-0.5,0],[cap_d/2,0.5],
            [cap_d/2,1.6],[cap_d/2-0.6,2.2],[cap_d/2,2.8],            // grip groove
            [cap_d/2,cap_h-1.0],[cap_d/2-1.0,cap_h],[0,cap_h]]);
        // flexure relief around the hub
        translate([0,0,-1]) difference() {
            cylinder(r=cap_relief_r, h=1+cap_finger_l);
            translate([0,0,-1]) cylinder(d=cap_hub_d, h=cap_finger_l+3);
        }
        // three slots split the hub into fingers
        for (a=[0,120,240]) rotate(a) translate([0,-0.35,-1]) cube([cap_hub_d/2+0.3, 0.7, 1+cap_finger_l]);
        // bore with an internal snap bead
        rotate_extrude($fn=48) polygon([[0,-1],[rb,-1],[rb,z_g-0.1],[rbd,z_g+0.15],[rbd,z_g+0.85],
                                         [rb,z_g+1.1],[rb,3.1],[0,3.1]]);
    }
}
module cap() { translate([0,0,cap_h]) rotate([180,0,0]) cap_front_view(); }

// ---------------------------------------------------------------------
// Retaining clip (flat). Snaps into the post groove behind the boss.
// ---------------------------------------------------------------------
module clip() {
    id = clip_groove_d + 0.1;
    difference() {
        hull() { cylinder(d=clip_od, h=clip_t, $fn=48); translate([-clip_od/2-1.5,0,0]) cylinder(d=3, h=clip_t, $fn=24); }
        translate([0,0,-1]) cylinder(d=id, h=clip_t+2, $fn=48);
        // mouth narrower than the groove, flared at the entry
        translate([0,0,-1]) linear_extrude(clip_t+2) polygon([[0,-1.4],[clip_od/2-1.2,-1.4],[clip_od/2+1,-2.6],
                                                             [clip_od/2+1,2.6],[clip_od/2-1.2,1.4],[0,1.4]]);
    }
}

// ---------------------------------------------------------------------
// Reader carrier (front view: z=0 against the baffle's rear face).
// Origin = antenna centre = platter centre. Printed baffle side down.
// ---------------------------------------------------------------------
function board_to_carrier(p) = [p[0]-hat_ant_c[0], p[1]-hat_ant_c[1]];
bx0 = -hat_ant_c[0]; by0 = -hat_ant_c[1]; bx1 = bx0 + hat_l; by1 = by0 + hat_w;
bcy = (by0 + by1)/2;

module carrier_outline2d() {
    translate([(bx0+bx1)/2, bcy]) rounded_rect([hat_l + 2*carrier_ear, hat_w + 2*carrier_rim], 3);
}
module reader_carrier_front_view() {
    difference() {
        linear_extrude(carrier_t) difference() {
            carrier_outline2d();
            difference() {
                translate([(bx0+bx1)/2, bcy]) square([hat_l - 2*carrier_inset, hat_w - 2*carrier_inset], center=true);
                for (h=hat_holes) translate(board_to_carrier(h)) circle(d=9);
            }
            // adjustment slots for #4 pan-head wood screws into the baffle
            for (sx=[bx0 - carrier_ear/2, bx1 + carrier_ear/2]) {
                translate([sx, bcy + hat_w/2 - 9]) slot2d(2*slot_travel, wood_screw_d + 0.4, true);
                translate([sx, bcy - hat_w/2 + 9]) slot2d(2*slot_travel, wood_screw_d + 0.4, false);
            }
            // V notches on the antenna centre lines, for lining up with the window
            for (y=[by0 - carrier_rim, by1 + carrier_rim]) translate([0,y]) rotate(45) square(2.2, center=true);
            for (x=[bx0 - carrier_ear, bx1 + carrier_ear]) translate([x,0]) rotate(45) square(2.2, center=true);
        }
        // M2.5 holes for the nylon standoffs; screw heads sunk on the baffle side
        for (h=hat_holes) translate(board_to_carrier(h)) {
            translate([0,0,-1]) cylinder(d=m25_clear_d, h=carrier_t+2, $fn=32);
            translate([0,0,-1]) cylinder(d=m25_head_d + 0.6, h=1 + m25_head_h + 0.2, $fn=32);
        }
        // "TOP" engraved on the rear face, top rim (mirrored so it reads from behind)
        translate([(bx0+bx1)/2, by1 + carrier_rim/2 - 1.2, carrier_t-0.4]) mirror([1,0,0]) label("TOP", 2.6, 1);
    }
}
// Printed with the baffle face down, exactly as modelled.
module reader_carrier() { reader_carrier_front_view(); }

// ---------------------------------------------------------------------
// Optional grille frame (front view: z=0 on the baffle, cloth on z=depth).
// U-channel ring, open at the back; rear reliefs clear the flange corners.
// Printed FRONT FACE DOWN.
// ---------------------------------------------------------------------
module grille_frame_front_view() {
    D = grille_depth; ro = grille_od/2; ri = grille_id/2; c = 1.2;
    difference() {
        union() {
            // front face with chamfered edges for the cloth
            translate([0,0,D-grille_face_t]) rotate_extrude($fn=192) polygon([[ri,0],[ro,0],[ro,grille_face_t-c],[ro-c,grille_face_t],
                                                                              [ri+c,grille_face_t],[ri,grille_face_t-c]]);
            // outer and inner walls
            difference() { cylinder(r=ro, h=D-grille_face_t+0.01, $fn=192); translate([0,0,-1]) cylinder(r=ro-2.4, h=D+2, $fn=192); }
            difference() { cylinder(r=ri+2.0, h=D-grille_face_t+0.01, $fn=192); translate([0,0,-1]) cylinder(r=ri, h=D+2, $fn=192); }
            // peg bosses beside the straight flange edges
            for (a=[0,90,180,270]) rotate(a) translate([grille_peg_r,0,0]) cylinder(d=9, h=D-0.5, $fn=48);
            // four radial ribs for stiffness
            for (a=[45,135,225,315]) rotate(a) translate([ri+1,-1,0]) cube([ro-ri-2, 2, D-0.5]);
        }
        // peg holes, blind from the back
        for (a=[0,90,180,270]) rotate(a) translate([grille_peg_r,0,-1]) cylinder(d=grille_peg_d, h=D-grille_face_t-0.5, $fn=32);
        // relief over the square driver flange
        translate([0,0,-1]) linear_extrude(1 + drv_flange_t + 0.5) square(drv_flange + 1, center=true);
    }
}
module grille_frame() { translate([0,0,grille_depth]) rotate([0,180,0]) grille_frame_front_view(); }

// ---------------------------------------------------------------------
// Week-1 coupons
// ---------------------------------------------------------------------
ladder_ds = [for (i=[0:8]) 2.6 + 0.1*i];
ladder_txt = ["2.6","2.7","2.8","2.9","3.0","3.1","3.2","3.3","3.4"];
module post_fit_ladder() {
    pitch = 9.5; n = len(ladder_ds); L = n*pitch + 4; W = 17;
    difference() {
        translate([-L/2,-W/2,0]) cube([L,W,2]);
        translate([-L/2+2,-W/2+1.2,1.6]) label("DISC HOLE", 2.2, 1, "left", "bottom");
    }
    for (i=[0:n-1]) translate([-L/2 + 2 + pitch*(i+0.5), 0, 0]) {
        d = ladder_ds[i]; h = disc_t + 2;
        translate([0, 3.5, 2]) rotate_extrude($fn=48) polygon([[0,0],[d/2,0],[d/2,h-0.3],[d/2-0.3,h],[0,h]]);
        translate([0, -2.6, 2]) label(ladder_txt[i], 2.6, 0.6);
    }
}

module nfc_skin(t, txt) {
    s = 40;
    translate([-s/2,-s/2,0]) cube([s,s,t]);
    translate([-s/2+1.5, -s/2+1.2, t]) label(txt, 3.5, 0.4, "left", "bottom");
}

// Lay the HAT on this, antenna face up, holes aligned (front view).
module hat_check() {
    th = 1.2; rim = 3;
    translate([-(bx0+bx1)/2, -bcy, 0]) {
        difference() {
            linear_extrude(th) union() {
                difference() {
                    translate([bx0,by0]) square([hat_l,hat_w]);
                    translate([bx0+rim,by0+rim]) square([hat_l-2*rim,hat_w-2*rim]);
                }
                for (h=hat_holes) translate(board_to_carrier(h)) circle(d=7);
                // antenna centre lines across the board, and the coil outline
                translate([bx0, -0.5]) square([hat_l, 1]);
                translate([-0.5, by0]) square([1, hat_w]);
                difference() { square(hat_ant_size, center=true); square(hat_ant_size-2, center=true); }
                circle(d=6);
            }
            for (h=hat_holes) translate(board_to_carrier(h)) translate([0,0,-1]) cylinder(d=hat_hole_d, h=th+2, $fn=32);
            translate([0,0,-1]) cylinder(d=1.5, h=th+2, $fn=16);   // centre prick
        }
        translate([(bx0+bx1)/2, by1-rim/2, th]) label("TOP  FRONT VIEW", 2.2, 0.5);
        translate([bx0+rim/2+0.2, bcy, th]) rotate(90) label("HAT", 2.2, 0.5);
    }
}

// Stack-up jig: lay on the HAT antenna, put a skin square on top, then a
// disc. Reproduces the cabinet's board-to-skin distance (baffle + carrier).
module stack_jig() {
    H = stack_gap; o = 48; i = 30;
    difference() {
        translate([-o/2,-o/2,0]) cube([o,o,1.6]);
        translate([-i/2,-i/2,-1]) cube([i,i,4]);
    }
    for (x=[-1,1], y=[-1,1]) translate([x*17.5, y*17.5, 0]) cylinder(d=6, h=H, $fn=32);
    translate([0, -o/2 + 3.6, 1.6]) label(str("GAP ", H), 3, 0.6);
}
