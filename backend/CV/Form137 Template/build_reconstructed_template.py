"""Build the pipeline files for the reconstructed 1994-95 DECS Form 137-A template.

Inputs (next to this script, produced by make_form137.py):
    Form137-A_1994-95_Reconstructed_regions.json   969 regions, mm + page fractions
    Form137-A_1994-95_Reconstructed_A3.pdf         labelled reconstructed blank

Outputs:
    ../regions_1994_reconstructed.json
        Regions file in the format form137_ocr.load_regions() reads (fractional
        [x1, y1, x2, y2] boxes). 968 text regions are fields; the pasted-photo
        area is kept under the metadata key "_non_text_regions" so it is
        preserved but never OCR'd. _reference_image points at the PNG below.
    Form137-A_1994-95_Reconstructed_reference.png
        The reconstructed blank rendered at REF_DPI (requires `pdftoppm` from
        poppler; skipped with a message if it is not installed - the committed
        PNG is then used as-is).
    Form137-A_1994-95_field_positions.csv
        One row per region (all 969): key, section, mm box, page fractions,
        data type, short-row flag - the human-readable field-position table.
    ../templates/decs_137a_rev_1960_reconstructed_1994.template.json
        Structural template (templates/template.schema.json), status
        'reconstructed_for_evaluation', reference kind 'reconstructed_structure'.

No photograph is read by this script. Everything is derived from the regions JSON.
Usage: python build_reconstructed_template.py [--render]
"""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CV = HERE.parent
SRC_REGIONS = HERE / "Form137-A_1994-95_Reconstructed_regions.json"
SRC_PDF = HERE / "Form137-A_1994-95_Reconstructed_A3.pdf"
REF_PNG = HERE / "Form137-A_1994-95_Reconstructed_reference.png"
OUT_REGIONS = CV / "regions_1994_reconstructed.json"
OUT_TEMPLATE = CV / "templates" / "decs_137a_rev_1960_reconstructed_1994.template.json"
OUT_CSV = HERE / "Form137-A_1994-95_field_positions.csv"
REF_DPI = 200
SHORT_ROW_MM = 4.5


def data_type_for(key):
    k = key.lower()
    last = k.split(".")[-1]
    if k == "i.name" or last == "name":
        return "name"
    if "date" in last:
        return "date"
    if last == "sex":
        return "sex"
    if last in ("school", "elem_school", "footer_school"):
        return "school"
    if last in ("division", "elem_division", "footer_division", "place_of_birth"):
        return "place"
    if last.startswith("rating_") or last in ("final_rating", "elem_general_average"):
        return "grade"
    if last in ("units", "periods_per_wk", "score", "iq", "pctile_rank", "days_present", "times_absent",
                "times_tardy", "books_read"):
        return "count"          # small whole numbers; no shared validator (validators."decimal" is a 50-100 grade check)
    if last in ("sy_from", "sy_to"):
        return "year_suffix"    # the two digits written after a printed "19"
    return "text"


def ocr_hints(key, dtype):
    hints = {}
    if dtype in ("grade", "count"):
        hints["whitelist"] = "0123456789."
        hints["ocr_psm"] = 7
    elif dtype == "year_suffix":
        hints["whitelist"] = "0123456789"
        hints["ocr_psm"] = 7
    elif key.startswith(("V.", "VI.")):
        hints["ocr_psm"] = 10     # single-character codes (E/A/N, 1-5)
    else:
        hints["ocr_psm"] = 7
    return hints


def render_reference():
    if REF_PNG.exists() and "--render" not in sys.argv:
        print(f"keeping existing {REF_PNG.name} (pass --render to re-render it from the PDF)")
        return
    exe = shutil.which("pdftoppm")
    if not exe:
        print(f"pdftoppm not found - keeping the existing {REF_PNG.name}" if REF_PNG.exists()
              else "pdftoppm not found and no reference PNG present - install poppler-utils and re-run")
        return
    with tempfile.TemporaryDirectory() as td:
        subprocess.run([exe, "-r", str(REF_DPI), "-gray", "-png", "-singlefile", str(SRC_PDF),
                        str(Path(td) / "ref")], check=True)
        shutil.copyfile(Path(td) / "ref.png", REF_PNG)


def main():
    src = json.loads(SRC_REGIONS.read_text(encoding="utf-8"))
    regions = src["regions"]
    if len(regions) != 969:
        sys.exit(f"expected 969 regions, found {len(regions)}")
    render_reference()

    pipeline = {
        "_fixed_rotation": 0,
        "_raw_aspect": "landscape",
        "_reference_image": f"{HERE.name}/{REF_PNG.name}",
        "_template_id": "decs_137a_rev_1960_reconstructed_1994",
        "_template_status": "reconstructed_for_evaluation",
        "_label": src["label"],
        "_provenance": src["provenance"],
        "_region_count": len(regions),
        "_non_text_regions": {},
    }
    for key, r in regions.items():
        box = [r["x"], r["y"], round(r["x"] + r["w"], 5), round(r["y"] + r["h"], 5)]
        section = key.split(".")[0]
        if key == "photo":
            pipeline["_non_text_regions"][key] = {"coordinates": box, "unit": "fraction", "section": section,
                                                  "note": r.get("note", "")}
            continue
        dtype = data_type_for(key)
        entry = {"coordinates": box, "unit": "fraction", "type": "handwritten", "data_type": dtype,
                 "section": section, "h_mm": r["h_mm"], "short_row": r["h_mm"] <= SHORT_ROW_MM}
        entry.update(ocr_hints(key, dtype))
        if entry["short_row"]:
            # Opt-in pipeline behaviour (form137_ocr): strip the printed ruling lines before
            # Tesseract and pad the crop vertically, because handwriting rides over the rules.
            entry["remove_ruling_lines"] = True
            entry["crop_pad"] = [0.02, 0.12]
        pipeline[key] = entry
    OUT_REGIONS.write_text(json.dumps(pipeline, indent=1, ensure_ascii=False), encoding="utf-8")

    import csv
    with open(OUT_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["key", "section", "x_mm", "y_mm", "w_mm", "h_mm", "x_frac", "y_frac", "w_frac", "h_frac",
                    "data_type", "short_row_le_4_5mm", "ocr"])
        for key, r in regions.items():
            text = key != "photo"
            w.writerow([key, key.split(".")[0], r["x_mm"], r["y_mm"], r["w_mm"], r["h_mm"], r["x"], r["y"],
                        r["w"], r["h"], data_type_for(key) if text else "image", r["h_mm"] <= SHORT_ROW_MM,
                        "yes" if text else "no (pasted photo area)"])

    # ---------------- structural template (schema) ----------------
    W = round(src["page"]["width_mm"] / 25.4 * REF_DPI)
    H = round(src["page"]["height_mm"] / 25.4 * REF_DPI)
    if REF_PNG.exists():                      # frame = the reference image's real pixel size
        from PIL import Image
        with Image.open(REF_PNG) as im:
            W, H = im.size

    def px(r):
        return [round(r["x"] * W, 1), round(r["y"] * H, 1), round((r["x"] + r["w"]) * W, 1),
                round((r["y"] + r["h"]) * H, 1)]

    fields, sections = [], {}
    for key, r in regions.items():
        b = px(r)
        sec = key.split(".")[0]
        s = sections.setdefault(sec, list(b))
        sections[sec] = [min(s[0], b[0]), min(s[1], b[1]), max(s[2], b[2]), max(s[3], b[3])]
        if key == "photo":
            continue
        fields.append({"id": key, "box": b, "content": "handwritten", "data_type": data_type_for(key)})
    blocks = []
    for bi in range(1, 5):
        pre = f"IV.block{bi}"
        t = regions[f"{pre}.table"]
        rows = sorted({regions[f"{pre}.row{r:02d}.subject"]["y"] for r in range(1, 10)})
        row_lines = [round(y * H, 1) for y in rows] + [round((t["y"] + t["h"]) * H, 1)]
        names = ["subject", "teacher", "periods_per_wk"] + [f"rating_{i}" for i in range(1, 7)] + ["final_rating", "units"]
        cols = [round(regions[f"{pre}.row01.{n}"]["x"] * W, 1) for n in names]
        last = regions[f"{pre}.row01.units"]
        cols.append(round((last["x"] + last["w"]) * W, 1))
        sem = {"subject": "subject", "teacher": "teacher", "periods_per_wk": "periods_per_week",
               "final_rating": "final_rating", "units": "units"}
        columns = [{"id": n, "semantic": sem.get(n, "period_rating"),
                    "period": int(n.split("_")[1]) if n.startswith("rating_") else None,
                    "data_type": data_type_for(n)} for n in names]
        hdr = [{"id": f"{pre}.{k}", "box": px(regions[f"{pre}.{k}"]), "content": "handwritten",
                "data_type": data_type_for(k)} for k in ("year", "school", "sy_from", "sy_to")]
        blocks.append({"id": pre, "box": px(t), "header_fields": hdr,
                       "table": {"row_lines": row_lines, "column_lines": cols, "columns": columns}})
    pa = src["printed_area_mm"]
    sx, sy = W / src["page"]["width_mm"], H / src["page"]["height_mm"]
    x0, y0 = pa["x"] * sx, pa["y"] * sy
    x1, y1 = (pa["x"] + pa["w"]) * sx, (pa["y"] + pa["h"]) * sy
    ref_sha = hashlib.sha256(REF_PNG.read_bytes()).hexdigest() if REF_PNG.exists() else None
    template = {
        "template_id": "decs_137a_rev_1960_reconstructed_1994",
        "version": "0.1.0",
        "status": "reconstructed_for_evaluation",
        "printing": {
            "form_name": "Form 137-A, Secondary School Permanent Cumulative Record",
            "revision_label": "Revised March 1960",
            "issuer": "DECS (printing assumed in use for 1994-95 records; not confirmed against an original blank)",
            "known_variants": ["BPS-headed printing (1983-era record) differs in typesetting"],
            "verified_by": None,
        },
        "frame": {"width": W, "height": H, "units": "pixels_at_reference_resolution", "orientation": "landscape"},
        "reference": {"kind": "reconstructed_structure",
                      "image": f"backend/CV/{HERE.name}/{REF_PNG.name}",
                      "image_sha256": ref_sha, "contains_student_data": False, "features": None},
        "anchors": [
            {"id": "frame_top_left", "kind": "table_corner", "point": [round(x0, 1), round(y0, 1)]},
            {"id": "frame_top_right", "kind": "table_corner", "point": [round(x1, 1), round(y0, 1)]},
            {"id": "frame_bottom_left", "kind": "table_corner", "point": [round(x0, 1), round(y1, 1)]},
            {"id": "frame_bottom_right", "kind": "table_corner", "point": [round(x1, 1), round(y1, 1)]},
        ],
        "sections": [{"id": k, "box": v} for k, v in sections.items()],
        "academic_blocks": blocks,
        "fields": fields,
        "validation": {"min_inlier_ratio": None, "min_spatial_coverage": None,
                       "max_anchor_reprojection_px": None, "min_anchor_count": None,
                       "calibrated_on": "synthetic pages only (see FORM137A_1994_VALIDATION_REPORT.md)"},
        "provenance": {**src["provenance"], "label": src["label"],
                       "region_count": len(regions), "non_text_regions": ["photo"],
                       "source_regions_file": f"backend/CV/{HERE.name}/{SRC_REGIONS.name}"},
    }
    OUT_TEMPLATE.parent.mkdir(parents=True, exist_ok=True)
    OUT_TEMPLATE.write_text(json.dumps(template, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{OUT_REGIONS.name}: {len(pipeline) - 9} text regions + {len(pipeline['_non_text_regions'])} non-text")
    print(f"{OUT_TEMPLATE.name}: {len(fields)} fields, frame {W}x{H}")
    print(f"{REF_PNG.name}: sha256 {ref_sha}")


if __name__ == "__main__":
    main()
