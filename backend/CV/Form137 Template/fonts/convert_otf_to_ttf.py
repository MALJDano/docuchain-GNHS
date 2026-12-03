"""Convert the TeX Gyre OpenType (CFF) fonts to TrueType so ReportLab can embed them.

ReportLab's TTFont cannot read CFF-flavoured .otf files. This converts cubic
outlines to quadratic ones (fontTools cu2qu, max error 1 font unit); advance
widths and vertical metrics are copied unchanged, so text widths on the form
are identical. TeX Gyre is distributed under the GUST Font License (see
GUST-FONT-LICENSE.txt), which permits redistribution and modification.

Usage: python convert_otf_to_ttf.py <dir with texgyre*.otf> [out_dir]
"""
import sys
from pathlib import Path

from fontTools.ttLib import TTFont, newTable
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.ttGlyphPen import TTGlyphPen

NEEDED = ["texgyreschola-regular", "texgyreschola-bold", "texgyreschola-bolditalic",
          "texgyreheros-bold", "texgyreheroscn-bold"]


def otf_to_ttf(src, dst, max_err=1.0):
    font = TTFont(src)
    glyph_order = font.getGlyphOrder()
    gs = font.getGlyphSet()
    glyf = newTable("glyf")
    glyf.glyphOrder = glyph_order
    glyf.glyphs = {}
    for name in glyph_order:
        pen = TTGlyphPen(gs)
        gs[name].draw(Cu2QuPen(pen, max_err, reverse_direction=True))
        glyf.glyphs[name] = pen.glyph()
    font["glyf"] = glyf
    font["loca"] = newTable("loca")
    maxp = font["maxp"]
    maxp.tableVersion = 0x00010000
    for k in ("maxZones", "maxTwilightPoints", "maxStorage", "maxFunctionDefs", "maxInstructionDefs",
              "maxStackElements", "maxSizeOfInstructions", "maxComponentElements"):
        setattr(maxp, k, 0)
    maxp.maxZones = 1
    maxp.maxComponentDepth = 0
    font["post"].formatType = 2.0
    font["post"].extraNames = []
    font["post"].mapping = {}
    font["head"].glyphDataFormat = 0
    for t in ("CFF ", "VORG"):
        if t in font:
            del font[t]
    font.sfntVersion = "\x00\x01\x00\x00"
    font.save(dst)


def main():
    src_dir = Path(sys.argv[1])
    out_dir = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parent
    for stem in NEEDED:
        otf_to_ttf(str(src_dir / f"{stem}.otf"), str(out_dir / f"{stem}.ttf"))
        print("wrote", out_dir / f"{stem}.ttf")


if __name__ == "__main__":
    main()
