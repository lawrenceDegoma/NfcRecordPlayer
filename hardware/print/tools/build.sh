#!/usr/bin/env bash
# shellcheck disable=SC2016  # single-quoted OpenSCAD snippets are meant literally
# Export every printed part and plate to STL, and render PNG previews.
# Needs OpenSCAD 2025+ on PATH (manifold backend). Run from anywhere:
#   hardware/print/tools/build.sh
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
scad="$here/scad"; stl="$here/stl"; png="$here/png"
mkdir -p "$stl/parts" "$stl/plates" "$png"
OS=(openscad --backend=manifold --export-format=binstl)

part() {  # part <out-name> <file.scad> [-D defs...]
  local name="$1" file="$2"; shift 2
  "${OS[@]}" -o "$stl/parts/$name.stl" "$@" "$scad/$file" >/dev/null 2>&1 \
    || { echo "FAILED $name"; "${OS[@]}" -o /dev/null "$@" "$scad/$file"; exit 1; }
  echo "part  $name"
}
part platter           platter.scad
part post              post_cap.scad       -D 'part="post"'
part cap               post_cap.scad       -D 'part="cap"'
part clip              post_cap.scad       -D 'part="clip"'
part reader_carrier    reader_carrier.scad
part grille_frame      grille_frame.scad
part coupon_ladder     coupons.scad        -D 'part="ladder"'
part coupon_skin_1p5   coupons.scad        -D 'part="skin15"'
part coupon_skin_2p0   coupons.scad        -D 'part="skin20"'
part coupon_hat_check  coupons.scad        -D 'part="hat"'
part coupon_stack_jig  coupons.scad        -D 'part="jig"'
part coupon_platter_sample coupons.scad    -D 'part="sample"'

for p in A B C D E; do
  case $p in
    A) n=plateA_week1_coupons;;   B) n=plateB_week1_reader_carrier;;
    C) n=plateC_week2_platter;;   D) n=plateD_week2_post_cap;;
    E) n=plateE_week3_grille_frames;;
  esac
  "${OS[@]}" -o "$stl/plates/$n.stl" -D "plate=\"$p\"" "$scad/plates.scad" >/dev/null 2>&1
  echo "plate $n"
  openscad -o "$png/$n.png" -D "plate=\"$p\"" --render --imgsize=1000,800 \
    --colorscheme=Tomorrow --camera=0,0,0,50,0,25,0 --viewall --autocenter "$scad/plates.scad" >/dev/null 2>&1
done

# Part previews in the assembled (front-view) orientation
prev() {  # prev <name> <openscad expression>
  local tmp; tmp="$(mktemp -t prev).scad"
  printf 'include <%s/measurements.scad>\ninclude <%s/lib.scad>\n%s\n' "$scad" "$scad" "$2" > "$tmp"
  local mode=--render; [[ "$1" == *section* ]] && mode=--preview
  openscad -o "$png/$1.png" $mode --imgsize=1000,800 --colorscheme=Tomorrow \
    --camera=0,0,0,"${3:-55}",0,"${4:-30}",0 --viewall --autocenter "$tmp" >/dev/null 2>&1
  rm -f "$tmp"; echo "png   $1"
}
prev platter_front   'platter_front_view();' 0 0
prev platter_rear    'rotate([0,180,0]) platter_front_view();' 0 0
prev platter_section 'module sl(c){ color(c) linear_extrude(0.1) projection(cut=true) rotate([-90,0,0]) children(); } sl("dimgray") platter_front_view(); sl("orange") translate([0,0,platter_t]) post_front_view(); sl("tan") translate([0,0,platter_t+0.5+disc_t]) cap_front_view(); sl("red") translate([0,0,-clip_t-0.05]) clip(); sl("black") translate([0,0,platter_t+0.5]) difference(){cylinder(d=disc_d,h=disc_t); translate([0,0,-1]) cylinder(d=disc_hole_d,h=5);} sl("royalblue") translate([0,0,-stack_gap-hat_t]) translate([-hat_ant_c[0],-hat_ant_c[1],0]) cube([hat_l,hat_w,hat_t]); sl("burlywood") translate([0,0,-baffle_t]) difference(){ translate([-75,-40,0]) cube([150,80,baffle_t]); translate([-window_w/2,-window_w/2,-1]) cube([window_w,window_w,baffle_t+2]); }' 0 0
prev post_cap_section 'module sl(c){ color(c) linear_extrude(0.1) projection(cut=true) rotate([-90,0,0]) children(); } sl("orange") post_front_view(); sl("tan") translate([0,0,0.5+disc_t]) cap_front_view(); sl("black") translate([0,0,0.5]) difference(){cylinder(d=24,h=disc_t); translate([0,0,-1]) cylinder(d=disc_hole_d,h=5);} sl("dimgray") translate([0,0,-platter_t]) difference(){ cylinder(d=24,h=platter_t); platter_socket(platter_t);} sl("red") translate([0,0,-platter_t-clip_t-0.05]) clip();' 0 0
prev reader_carrier_rear 'reader_carrier_front_view(); color("green",0.5) for(h=hat_holes) translate([h[0]-hat_ant_c[0],h[1]-hat_ant_c[1],carrier_t]) cylinder(d=4.5,h=standoff_l,$fn=6); color("royalblue",0.6) translate([-hat_ant_c[0],-hat_ant_c[1],carrier_t+standoff_l]) cube([hat_l,hat_w,hat_t]);' 40 200
prev grille_frame_rear 'rotate([0,180,0]) grille_frame_front_view();' 40 0
echo "done"
