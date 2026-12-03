# Fonts for make_form137.py

`make_form137.py` uses these files from this folder. Nothing outside the project is needed.

| File | Used as |
|---|---|
| texgyreschola-regular.ttf | body labels ("Schola") |
| texgyreschola-bold.ttf | section headings |
| texgyreschola-bolditalic.ttf | "DECS Form 137-A" |
| texgyreheros-bold.ttf | title and the RECONSTRUCTED label |
| texgyreheroscn-bold.ttf | registered but currently unused |

## Origin and licence
- **Fonts:** TeX Gyre Schola and TeX Gyre Heros by the GUST e-foundry, version 2.x as shipped in Debian `fonts-texgyre 20180621-6`.
- **Licence:** GUST Font License (`GUST-FONT-LICENSE.txt`), which allows redistribution and modification. The upstream READMEs are included.
- **Conversion:** the upstream files are OpenType/CFF (`.otf`), which ReportLab cannot embed. They were converted to TrueType with `convert_otf_to_ttf.py` (fontTools cu2qu, maximum error of 1 font unit). Advance widths and vertical metrics are unchanged.
  - Check: rendered at 150 dpi, the form body produced with these files is pixel-identical to the earlier `Form137-A_Blank_A3.pdf`. Only the new margin label differs.

## Override
To use another folder that holds the same five file names, set `DOCUCHAIN_FORM137_FONT_DIR=/path/to/fonts`.

If a file is missing, the script stops with an error that names the file.

These are stand-in typefaces. The original 1960s/1990s printing used a Century Schoolbook-style face, which TeX Gyre Schola only approximates.
