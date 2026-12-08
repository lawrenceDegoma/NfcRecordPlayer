"""Check every exported STL: watertight, consistent winding, positive volume,
bounding box, and (for plates) fit on the library bed.

Run:  uv run --no-project --python 3.12 --with trimesh --with numpy --with networkx --with scipy hardware/print/tools/check_stl.py
"""

from __future__ import annotations

import pathlib
import sys

import trimesh

ROOT = pathlib.Path(__file__).resolve().parents[1]
BED = (215.0, 190.0)  # keep in step with bed_x / bed_y in scad/measurements.scad
MARGIN = 5.0  # leave room for a brim / skirt

# Expected bounding boxes (x, y, z) in mm, +/- 0.6 mm, for the default measurements.
EXPECT = {
    "platter": (118, 118, 4.5),
    "grille_frame": (104, 104, 11),
    "coupon_skin_1p5": (40, 40, 1.9),
    "coupon_skin_2p0": (40, 40, 2.4),
}


def main() -> int:
    ok = True
    rows = []
    for path in sorted((ROOT / "stl").rglob("*.stl")):
        mesh = trimesh.load_mesh(path)
        bodies = mesh.split(only_watertight=False)
        ext = mesh.bounds[1] - mesh.bounds[0]
        problems = []
        if not mesh.is_watertight:
            problems.append("not watertight")
        if not mesh.is_winding_consistent:
            problems.append("inconsistent winding")
        if mesh.volume <= 0:
            problems.append("non-positive volume")
        if abs(mesh.bounds[0][2]) > 1e-3:
            problems.append(f"not on bed (zmin {mesh.bounds[0][2]:.3f})")
        name = path.stem
        if name in EXPECT and any(abs(a - b) > 0.6 for a, b in zip(ext, EXPECT[name], strict=True)):
            problems.append(f"bbox {ext.round(2)} != expected {EXPECT[name]}")
        if path.parent.name == "plates":
            fits = (ext[0] <= BED[0] - 2 * MARGIN and ext[1] <= BED[1] - 2 * MARGIN) or (
                ext[1] <= BED[0] - 2 * MARGIN and ext[0] <= BED[1] - 2 * MARGIN
            )
            if not fits:
                problems.append(f"exceeds bed {BED} less {MARGIN} margin")
        ok &= not problems
        rows.append(
            f"{path.parent.name + '/' + name:42s} {ext[0]:6.1f} x {ext[1]:6.1f} x {ext[2]:5.1f}  "
            f"vol {mesh.volume / 1000:6.2f} cm3  bodies {len(bodies):2d}  "
            + ("OK" if not problems else "FAIL: " + "; ".join(problems))
        )
    print("\n".join(rows))
    print("ALL OK" if ok else "PROBLEMS FOUND")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
