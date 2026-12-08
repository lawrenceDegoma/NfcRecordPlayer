"""Generate 1:1 paper / Cricut templates as SVG and PDF.

Reads the measured values from ../scad/measurements.scad so the templates
follow the same numbers as the printed parts.

Run:  uv run --no-project --python 3.12 --with reportlab hardware/print/tools/make_templates.py

Layers (SVG groups and colours):
  cut    red    #FF0000   cut through (Cricut "Cut")
  score  blue   #0000FF   dashed, fold line (Cricut "Score")
  draw   black  #000000   pen / print marks (Cricut "Draw" or just print)
  guide  grey   #999999   notes, ruler, alignment: hide or delete before cutting
"""

from __future__ import annotations

import math
import pathlib
import re
from dataclasses import dataclass, field

from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

HERE = pathlib.Path(__file__).resolve().parents[1]
OUT = HERE / "templates"

STYLE = {
    "cut": dict(stroke="#FF0000", width=0.25, dash=None),
    "score": dict(stroke="#0000FF", width=0.25, dash=(2.0, 1.2)),
    "draw": dict(stroke="#000000", width=0.3, dash=None),
    "dash": dict(stroke="#000000", width=0.25, dash=(1.5, 1.5)),
    "guide": dict(stroke="#999999", width=0.2, dash=None),
}
LAYERS = ["cut", "score", "draw", "dash", "guide"]


def read_measurements() -> dict[str, float]:
    vals: dict[str, float] = {}
    text = (HERE / "scad" / "measurements.scad").read_text()
    for m in re.finditer(r"^\s*([a-z_0-9]+)\s*=\s*([0-9.]+)\s*;", text, re.M):
        vals[m.group(1)] = float(m.group(2))
    return vals


M = read_measurements()


# --------------------------------------------------------------------------
# Tiny drawing model: mm, origin top-left, y down. Rendered to SVG and PDF.
# --------------------------------------------------------------------------
@dataclass
class Sheet:
    w: float
    h: float
    items: list = field(default_factory=list)

    def circle(self, layer, cx, cy, r):
        self.items.append(("circle", layer, (cx, cy, r)))

    def rect(self, layer, x, y, w, h):
        self.poly(layer, [(x, y), (x + w, y), (x + w, y + h), (x, y + h)], closed=True)

    def line(self, layer, x1, y1, x2, y2):
        self.poly(layer, [(x1, y1), (x2, y2)], closed=False)

    def poly(self, layer, pts, closed=True):
        self.items.append(("poly", layer, (list(pts), closed)))

    def text(self, layer, x, y, s, size=3.0, anchor="start"):
        self.items.append(("text", layer, (x, y, s, size, anchor)))

    def cross(self, layer, cx, cy, size=6.0):
        self.line(layer, cx - size / 2, cy, cx + size / 2, cy)
        self.line(layer, cx, cy - size / 2, cx, cy + size / 2)

    def ruler(self, x, y, length=100):
        """Scale-check ruler (guide layer) plus a 50 mm check square."""
        self.line("draw", x, y, x + length, y)
        for i in range(length + 1):
            t = 4.0 if i % 10 == 0 else 2.5 if i % 5 == 0 else 1.5
            self.line("draw", x + i, y, x + i, y + t)
            if i % 10 == 0:
                self.text("draw", x + i, y + 7.5, str(i // 10), 2.5, "middle")
        self.text("draw", x + length + 3, y + 3, "cm", 2.5)
        self.rect("draw", x + length + 12, y - 8, 20, 20)
        self.text(
            "guide", x, y - 4, "SCALE CHECK: ruler = 100 mm, square = 20 x 20 mm. Print at 100% / Actual size.", 2.4
        )

    # ---- renderers ----
    def svg(self) -> str:
        out = [
            '<?xml version="1.0" encoding="UTF-8"?>',
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}mm" height="{self.h}mm" '
            f'viewBox="0 0 {self.w} {self.h}">',
        ]
        for layer in LAYERS:
            st = STYLE[layer]
            dash = f' stroke-dasharray="{st["dash"][0]} {st["dash"][1]}"' if st["dash"] else ""
            out.append(f'<g id="{layer}" fill="none" stroke="{st["stroke"]}" stroke-width="{st["width"]}"{dash}>')
            for kind, lay, p in self.items:
                if lay != layer:
                    continue
                if kind == "circle":
                    out.append(f'<circle cx="{p[0]:.3f}" cy="{p[1]:.3f}" r="{p[2]:.3f}"/>')
                elif kind == "poly":
                    pts, closed = p
                    d = "M " + " L ".join(f"{x:.3f} {y:.3f}" for x, y in pts) + (" Z" if closed else "")
                    out.append(f'<path d="{d}"/>')
                elif kind == "text":
                    x, y, s, size, anchor = p
                    s = s.replace("&", "&amp;").replace("<", "&lt;")
                    out.append(
                        f'<text x="{x:.2f}" y="{y:.2f}" font-family="Helvetica, Arial, sans-serif" '
                        f'font-size="{size}" text-anchor="{anchor}" fill="{st["stroke"]}" stroke="none">{s}</text>'
                    )
            out.append("</g>")
        out.append("</svg>")
        return "\n".join(out) + "\n"

    def draw_pdf(self, c: canvas.Canvas, dx=0.0, dy=0.0, page_h=None):
        """Draw onto a reportlab canvas; (dx,dy) shifts the sheet in mm."""
        H = page_h if page_h is not None else self.h

        def P(x, y):
            return (x + dx) * mm, (H - (y + dy)) * mm

        for layer in LAYERS:
            st = STYLE[layer]
            r, g, b = (int(st["stroke"][i : i + 2], 16) / 255 for i in (1, 3, 5))
            c.setStrokeColorRGB(r, g, b)
            c.setFillColorRGB(r, g, b)
            c.setLineWidth(st["width"] * mm)
            c.setDash([v * mm for v in st["dash"]] if st["dash"] else [])
            for kind, lay, p in self.items:
                if lay != layer:
                    continue
                if kind == "circle":
                    x, y = P(p[0], p[1])
                    c.circle(x, y, p[2] * mm, stroke=1, fill=0)
                elif kind == "poly":
                    pts, closed = p
                    path = c.beginPath()
                    path.moveTo(*P(*pts[0]))
                    for q in pts[1:]:
                        path.lineTo(*P(*q))
                    if closed:
                        path.close()
                    c.drawPath(path, stroke=1, fill=0)
                elif kind == "text":
                    x, y, s, size, anchor = p
                    c.setFont("Helvetica", size * 2.835)
                    X, Y = P(x, y)
                    {"start": c.drawString, "middle": c.drawCentredString, "end": c.drawRightString}[anchor](X, Y, s)

    def write(self, stem: str):
        OUT.mkdir(exist_ok=True)
        (OUT / f"{stem}.svg").write_text(self.svg())
        c = canvas.Canvas(str(OUT / f"{stem}.pdf"), pagesize=(self.w * mm, self.h * mm))
        c.setTitle(stem.replace("_", " "))
        self.draw_pdf(c)
        c.showPage()
        c.save()
        print("wrote", stem)


LETTER = (215.9, 279.4)
NOTE_EST = "Values from scad/measurements.scad; any // MEASURE value there is a spec default until measured."


# --------------------------------------------------------------------------
# 1. Centre labels, 14 per sheet, inside the Cricut Print Then Cut area
# --------------------------------------------------------------------------
def centre_labels():
    s = Sheet(*LETTER)
    d = M["disc_label_d"]
    hole = 4.0
    pitch = d + 2.0
    ptc_w, ptc_h = 171.45, 234.95  # Cricut Print Then Cut max area (6.75 x 9.25 in)
    x0, y0 = (LETTER[0] - ptc_w) / 2, 8.0
    s.rect("guide", x0, y0, ptc_w, ptc_h)
    s.text("guide", x0, y0 - 2, "Cricut Print Then Cut area 6.75 x 9.25 in", 2.4)
    cols, rows = 3, 5
    gx = x0 + (ptc_w - cols * pitch) / 2 + pitch / 2
    gy = y0 + (ptc_h - rows * pitch) / 2 + pitch / 2
    n = 0
    for r in range(rows):
        for col in range(cols):
            if n == 14:
                break
            cx, cy = gx + col * pitch, gy + r * pitch
            s.circle("cut", cx, cy, d / 2)
            s.circle("cut", cx, cy, hole / 2)
            n += 1
    s.text(
        "guide",
        12,
        248,
        f"CENTRE LABELS x14   label {d:g} mm (MEASURE the flat label area), centre hole {hole:g} mm. "
        "Blank: add artwork in Design Space.",
        2.6,
    )
    s.ruler(25, 260)
    s.write("centre_labels_x14")


# --------------------------------------------------------------------------
# 2. Record sleeve: fold at the bottom, glue flap on the left, open right edge
# --------------------------------------------------------------------------
def sleeve():
    S = 116.0  # outer size: ~115 nominal, 116 leaves room for the Ø105 disc
    flap = 6.0
    inset = 2.0
    s = Sheet(*LETTER)
    fx, y0 = 40.0, 12.0
    outline = [
        (fx, y0),
        (fx + S, y0),
        (fx + S, y0 + 2 * S),
        (fx, y0 + 2 * S),
        (fx, y0 + S - inset),
        (fx - flap, y0 + S - inset - flap),
        (fx - flap, y0 + inset + flap),
        (fx, y0 + inset),
    ]
    s.poly("cut", outline)
    s.line("score", fx, y0 + S, fx + S, y0 + S)  # bottom fold
    s.line("score", fx, y0 + inset, fx, y0 + S - inset)  # glue-flap fold
    s.text("guide", fx + S / 2, y0 + S / 2, "BACK", 5, "middle")
    s.text("guide", fx + S / 2, y0 + 1.5 * S, "FRONT", 5, "middle")
    s.text("guide", fx - flap / 2 - 1.5, y0 + S / 2, "glue", 2.4, "middle")
    s.text("guide", fx + S + 3, y0 + S + 1, "fold", 2.6)
    s.text("guide", fx + S + 3, y0 + 1.5 * S, "open edge", 2.6)
    s.text(
        "guide",
        12,
        249,
        f"RECORD SLEEVE  {S:g} x {S:g} mm outer, pocket ~{S - flap - 0.5:.0f} x {S - 0.5:.0f} mm for the "
        f"Ø{M['disc_d']:g} disc. 250-300 gsm card. Cut red, score blue.",
        2.6,
    )
    s.ruler(25, 260)
    s.write("sleeve_dieline_116")


# --------------------------------------------------------------------------
# 3. Grille cloth circles (one per page; cut two)
# --------------------------------------------------------------------------
def grille_cloth():
    od = 104.0
    depth = M["drv_flange_t"] + M["drv_surround_h"] + 5  # grille_depth in lib.scad
    wrap = 10.0
    d = od + 2 * (depth + wrap)
    s = Sheet(*LETTER)
    cx, cy = LETTER[0] / 2, 20 + d / 2
    s.circle("cut", cx, cy, d / 2)
    s.circle("dash", cx, cy, od / 2)
    s.cross("draw", cx, cy, 8)
    s.text("guide", cx, cy + od / 2 + 6, "frame outline Ø104", 2.6, "middle")
    s.text(
        "guide",
        12,
        238,
        f"GRILLE CLOTH x2   Ø{d:.0f} mm = Ø104 frame + 2 x ({depth:g} frame depth + {wrap:g} wrap). "
        "Acoustic knit: fabric mat + rotary blade.",
        2.6,
    )
    s.ruler(25, 252)
    s.write("grille_cloth_circle")


# --------------------------------------------------------------------------
# 4. Front baffle drilling template (BUILD.md Rev A coordinates)
# --------------------------------------------------------------------------
def baffle_scene(ox: float, oy: float) -> Sheet:
    """Return a sheet with the baffle drawn with its top-left corner at (ox, oy)."""
    w = M["wall_t"]
    PW, PH = 262.0, 212.0
    s = Sheet(0, 0)

    def C(x, y):  # cabinet front-face coords -> sheet coords
        return ox + x - w, oy + y - w

    s.rect("cut", ox, oy, PW, PH)
    s.text("guide", ox + 2, oy + 4, "BAFFLE FRONT FACE   top-left corner = cabinet (9, 9)", 2.6)
    # speakers
    for sx in (64, 216):
        cx, cy = C(sx, 167)
        s.circle("cut", cx, cy, 77.5 / 2)
        s.circle("dash", cx, cy, 76.2 / 2)
        s.circle("guide", cx, cy, 104 / 2)
        s.cross("draw", cx, cy, 10)
        s.circle("draw", cx, cy, 0.8)
        s.text("draw", cx, cy - 6, f"speaker ({sx},167)", 2.6, "middle")
        s.text("draw", cx, cy + 9, "cut Ø77.5 / 3in saw Ø76.2", 2.2, "middle")
        pr = (83 / 2 + 1 + 104 / 2) / 2
        for a in (0, 90, 180, 270):
            px, py = cx + pr * math.cos(math.radians(a)), cy + pr * math.sin(math.radians(a))
            s.cross("draw", px, py, 4)
        s.text("guide", cx, cy + 52 + 4, "grille Ø104 + peg marks (size cups to the purchased pegs)", 2.0, "middle")
    # NFC window with corner starter holes
    wx, wy = C(110, 52)
    s.rect("cut", wx, wy, 60, 60)
    for qx, qy in ((wx + 3.5, wy + 3.5), (wx + 56.5, wy + 3.5), (wx + 3.5, wy + 56.5), (wx + 56.5, wy + 56.5)):
        s.circle("draw", qx, qy, 3.0)
    s.text("draw", wx + 30, wy + 52, "NFC window 60 x 60", 2.4, "middle")
    s.text("draw", wx + 30, wy + 55.5, "drill corners Ø6, saw between", 2.0, "middle")
    # platter outline, centre and hidden screw pilots
    pcx, pcy = C(140, 82)
    s.circle("dash", pcx, pcy, 59)
    s.cross("draw", pcx, pcy, 12)
    for a in (90, 210, 330):
        px, py = pcx + 45 * math.cos(math.radians(a)), pcy - 45 * math.sin(math.radians(a))
        s.circle("draw", px, py, 1.0)
        s.cross("draw", px, py, 5)
    s.text("draw", pcx + 2, pcy - 47.5, "platter screw pilot x3 (r 45)", 2.0)
    s.text("draw", pcx + 3, pcy - 2, "platter (140,82)", 2.2)
    # knob and LED
    for x, y, d, lab, sub, dy in (
        (140, 190, 7.5, "knob (140,190)", "bushing hole: MEASURE", 7.0),
        (140, 173, 5.0, "LED (140,173)", "Ø5: MEASURE bezel", -8.5),
    ):
        cx, cy = C(x, y)
        s.circle("cut", cx, cy, d / 2)
        s.cross("draw", cx, cy, 8)
        s.text("draw", cx, cy + dy, lab, 2.2, "middle")
        s.text("draw", cx, cy + dy + 2.8, sub, 1.9, "middle")
    s.text(
        "guide",
        ox,
        oy + PH + 5,
        "Rev A coordinates from hardware/BUILD.md. They may shift after the plywood-thickness "
        "redesign: check the latest BUILD.md before drilling.",
        2.4,
    )
    return s


def front_panel():
    # full size: fits tabloid/ledger landscape and A3 at 100%
    W, H = 330.0, 279.4
    s = Sheet(W, H)
    scene = baffle_scene(34, 22)
    s.items += scene.items
    s.text(
        "guide",
        34,
        14,
        "FRONT PANEL DRILLING TEMPLATE 1:1  (print on 11x17 / A3 at Actual size, or Cricut 12x12 mat)",
        3.2,
    )
    s.ruler(34, 258)
    s.write("front_panel_template_fullsize")

    # two letter pages, 30 mm overlap with alignment crosses
    PW = 262.0
    split = PW / 2
    overlap = 15.0
    path = OUT / "front_panel_template_letter_2pages.pdf"
    c = canvas.Canvas(str(path), pagesize=(LETTER[0] * mm, LETTER[1] * mm))
    c.setTitle("front panel template letter 2 pages")
    for page, (lo, hi) in enumerate(((0, split + overlap), (split - overlap, PW))):
        margin = 15.0
        ox = margin - lo
        oy = 30.0
        page_sheet = baffle_scene(ox, oy)
        for yy in (oy + 12, oy + 140, oy + 205):
            for xx in (split - overlap / 2, split + overlap / 2):
                page_sheet.cross("draw", ox + xx, yy, 8)
                page_sheet.circle("draw", ox + xx, yy, 2)
        c.saveState()
        p = c.beginPath()
        p.rect(margin * mm - 0.5 * mm, 0, (hi - lo + 1) * mm, LETTER[1] * mm)
        c.clipPath(p, stroke=0, fill=0)
        page_sheet.draw_pdf(c, page_h=LETTER[1])
        c.restoreState()
        tail = Sheet(*LETTER)
        tail.text(
            "guide",
            15,
            12,
            f"FRONT PANEL TEMPLATE  page {page + 1} of 2 ({'left' if page == 0 else 'right'} half). "
            "Overlap the pages until the circled crosses coincide, then tape.",
            2.8,
        )
        tail.text("guide", 15, 17, "Print on Letter at 100% / Actual size. Check the ruler first.", 2.6)
        tail.ruler(20, 258)
        tail.draw_pdf(c)
        c.showPage()
    c.save()
    print("wrote front_panel_template_letter_2pages")


if __name__ == "__main__":
    centre_labels()
    sleeve()
    grille_cloth()
    front_panel()
