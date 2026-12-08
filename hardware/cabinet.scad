// Dimensional fit study, mm. Set open_back=false for the assembled envelope.
// Coordinates in the build guide are x right, y down, z toward the rear.
open_back=true;
module panel(x,y,z,w,h,d) {translate([x,z,370-y-h]) cube([w,d,h]);}
module round_face(x,y,z,r,d) {translate([x,z,370-y]) rotate([-90,0,0]) cylinder(h=d,r=r,$fn=96);}
wood=[.40,.24,.14]; dark=[.13,.13,.12]; ply=[.77,.64,.46];
color(wood) {
 panel(0,0,0,280,9,160); panel(0,361,0,280,9,160);
 for(x=[0,271]) panel(x,9,0,9,352,160);
 panel(9,221,0,262,9,160); panel(9,230,154,262,131,6);
}
color(dark) difference(){
 panel(9,9,0,262,212,9);
 for(x=[64,216]) round_face(x,167,-1,38.5,11);
 panel(110,52,-1,60,60,11); // RF aperture; verify antenna position on coupon
 round_face(140,190,-1,3.5,11); // nominal only
}
color(ply) {
 for(x=[9,150]) {
  panel(x,114,9,121,6,140); // roof spans chamber and inner cheek
  panel(x,120,143,121,101,6); // rear cap spans cheek end
 }
 for(x=[124,150]) panel(x,120,9,6,101,134);
}
color([.16,.16,.15]) round_face(140,82,-4,59,4);
color([.09,.09,.09]) round_face(140,82,-6,52.5,2);
color([.73,.55,.32]) {round_face(140,82,-9,8,3); round_face(140,190,-13,10,13);}
color([.22,.22,.20]) for(x=[64,216]) round_face(x,167,-10,52,10);
color(ply) panel(28,85,74,146,3,64); // lift-out sled on two removable brackets
module slot(cx,cy) {hull() for(dx=[-17,17]) round_face(cx+dx,cy,153,2,9);}
color(dark) translate([0,open_back?90:0,0]) difference(){
 panel(9.5,9.5,154,261,211,6);
 for(cx=[62,111,160]) for(cy=[21,29,94,102]) slot(cx,cy);
 for(p=[[19,19],[261,19],[140,210]]) round_face(p[0],p[1],153,1.8,9);
}
