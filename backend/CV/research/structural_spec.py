"""
Manual structural reference renderer (Phase 1D remediation).

Renders a registration reference from a TEMPLATE SPECIFICATION only: vector
lines, table row/column lines and rendered printed text. No pixel of any
photograph is read or copied. Fillable areas (template fields and table cell
interiors) are verified empty after rendering.

    # render a spec (template JSON with a "drawing" section) to a reference
    python -m research.structural_spec render <spec.json> <out.png>

    # feasibility on SYNTHETIC pages only: does a rendered reference register
    # photographed pages, and how much does typeface fidelity matter?
    python -m research.structural_spec feasibility
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

import cv2
import numpy as np

CV_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CV_DIR))

PAPER = 255
INK = 25
TYPEFACES = {
    "hershey_simplex": cv2.FONT_HERSHEY_SIMPLEX,
    "hershey_duplex": cv2.FONT_HERSHEY_DUPLEX,
    "hershey_complex": cv2.FONT_HERSHEY_COMPLEX,
    "hershey_triplex": cv2.FONT_HERSHEY_TRIPLEX,
}


class FillableAreaNotEmpty(ValueError):
    pass


def _table_lines(spec):
    out = []
    for blk in spec.get("academic_blocks", []):
        t = blk["table"]
        rows, cols = t["row_lines"], t["column_lines"]
        out += [[cols[0], y, cols[-1], y, 2] for y in rows]
        out += [[x, rows[0], x, rows[-1], 2] for x in cols]
    return out


def fillable_boxes(spec, inset=4):
    """Field boxes and table cell interiors (excluding header row), shrunk by `inset`."""
    boxes = [f["box"] for f in spec.get("fields", [])]
    for blk in spec.get("academic_blocks", []):
        t = blk["table"]
        rows, cols = t["row_lines"], t["column_lines"]
        for y1, y2 in zip(rows[1:-1], rows[2:]):          # body rows (row 0 = column headings)
            for x1, x2 in zip(cols[:-1], cols[1:]):
                boxes.append([x1, y1, x2, y2])
        for f in blk.get("header_fields", []):
            boxes.append(f["box"])
    return [[x1 + inset, y1 + inset, x2 - inset, y2 - inset] for x1, y1, x2, y2 in boxes
            if x2 - x1 > 2 * inset and y2 - y1 > 2 * inset]


def render_spec(spec, typeface=None, include_labels=True, include_lines=True):
    """Reference image (grey uint8) from the spec's drawing + tables. Vector/text only."""
    w, h = spec["frame"]["width"], spec["frame"]["height"]
    img = np.full((h, w), PAPER, np.uint8)
    drawing = spec.get("drawing", {})
    if include_lines:
        for x1, y1, x2, y2, t in list(drawing.get("lines", [])) + _table_lines(spec):
            cv2.line(img, (int(x1), int(y1)), (int(x2), int(y2)), INK, max(1, int(t)), cv2.LINE_AA)
    if include_labels:
        face = TYPEFACES[typeface or drawing.get("typeface", "hershey_simplex")]
        for lab in drawing.get("labels", []):
            cv2.putText(img, lab["text"], (int(lab["origin"][0]), int(lab["origin"][1])), face,
                        float(lab["size"]), INK, int(lab.get("weight", 2)), cv2.LINE_AA)
    return img


def check_fillable_empty(img, spec, max_ink_frac=0.0):
    """Raise if any fillable area contains rendered ink (labels overlapping a field, etc.)."""
    bad = []
    for x1, y1, x2, y2 in fillable_boxes(spec):
        roi = img[int(y1):int(y2), int(x1):int(x2)]
        if roi.size and float((roi < 128).mean()) > max_ink_frac:
            bad.append([x1, y1, x2, y2])
    if bad:
        raise FillableAreaNotEmpty(f"{len(bad)} fillable area(s) contain ink, e.g. {bad[:3]}")


def write_reference(spec_path, out_png, typeface=None):
    """Render, verify fillable areas are empty, and write the clean-provenance sidecar."""
    spec_bytes = Path(spec_path).read_bytes()
    spec = json.loads(spec_bytes)
    img = render_spec(spec, typeface=typeface)
    check_fillable_empty(img, spec)
    out_png = Path(out_png)
    cv2.imwrite(str(out_png), img)
    prov = {
        "kind": "manual_structural_specification",
        "contains_student_pixels": False,
        "spec_file": Path(spec_path).name,
        "spec_sha256": hashlib.sha256(spec_bytes).hexdigest(),
        "template_status": spec.get("status"),
        "typeface": typeface or spec.get("drawing", {}).get("typeface", "hershey_simplex"),
        "verified_by": spec.get("printing", {}).get("verified_by"),
        "note": "Rendered from a specification only. Not an authentic blank form. "
                "Production use requires the template status 'verified'.",
    }
    out_png.with_name(out_png.stem + "_provenance.json").write_text(json.dumps(prov, indent=1))
    return img, prov


# --- Synthetic feasibility ----------------------------------------------------

def synthetic_t9_spec():
    """
    The synthetic T-9 layout as a drawing spec, transcribed from
    research/synthetic_forms.render_blank_form (code-defined, fictitious form).
    """
    ex = json.loads((CV_DIR / "templates" / "examples" / "synthetic_t9.template.json").read_text())
    from research import synthetic_forms as sf
    labels = [
        ("REPUBLIC OF SYNTHETICA", (620, 70), 1.3, 2),
        ("SAMPLE SECONDARY PERMANENT RECORD - TEST FORM 9", (360, 140), 1.25, 3),
        ("FORM T-9 (SYNTHETIC LAYOUT, NOT AN OFFICIAL DOCUMENT)", (520, 185), 0.8, 2),
        ("Name:", (90, 290), 1.1, 2), ("LRN:", (1250, 290), 1.1, 2),
        ("School:", (90, 390), 1.1, 2), ("School Year:", (1180, 390), 0.9, 2),
        ("SUBJECT", (330, 615), 1.0, 2),
        ("Q1", (940, 615), 1.0, 2), ("Q2", (1070, 615), 1.0, 2), ("Q3", (1200, 615), 1.0, 2),
        ("Q4", (1330, 615), 1.0, 2), ("FINAL", (1440, 615), 0.9, 2), ("UNITS", (1580, 615), 0.9, 2),
        ("REMARKS", (1740, 615), 0.9, 2),
        ("General Average:", (1300, 1385), 1.0, 2),
        ("Certified true copy - synthetic test layout", (90, 1460), 0.75, 2),
    ]
    # printed subject names sit in the first column of each body row
    labels += [(word, (100, 700 + 60 * i + 42), 0.85, 2) for i, word in enumerate(sf._LABEL_WORDS[:11])]
    ex["drawing"] = {
        "typeface": "hershey_simplex",
        "lines": [[290, 300, 1160, 300, 2], [1390, 300, 1910, 300, 2], [290, 400, 1160, 400, 2],
                  [1390, 400, 1910, 400, 2], [1640, 1400, 1910, 1400, 2]],
        "labels": [{"text": t, "origin": list(o), "size": s, "weight": wgt} for t, o, s, wgt in labels],
    }
    # NOTE: this synthetic form prints its subject names, so its table body is
    # not all fillable; check_fillable_empty is therefore not applied here.
    return ex


def cmd_feasibility(args):
    from research.phase1d_structure import anchors_from_lines, evaluate_one, line_mask
    from template_selection import _resize_long_edge
    spec = synthetic_t9_spec()
    pages = sorted((CV_DIR / "research_runs" / "datasets" / "synthetic_v1" / "pages").glob("*.jpg"))
    variants = {
        "same_typeface": dict(typeface="hershey_simplex"),
        "different_typeface_duplex": dict(typeface="hershey_duplex"),
        "lines_only": dict(include_labels=False),
    }
    out = {}
    for name, kw in variants.items():
        ref = render_spec(spec, **kw)
        ref_bgr = cv2.cvtColor(ref, cv2.COLOR_GRAY2BGR)
        lines = line_mask(ref_bgr)
        anchors = anchors_from_lines(lines)
        res = {}
        for p in pages:
            ev, _ = evaluate_one(_resize_long_edge(cv2.imread(str(p))), ref_bgr, ref, lines, anchors, {})
            res[p.stem] = {k: ev.get(k) for k in ("classify_inliers", "classify_pass", "reg_inliers",
                                                  "reg_inlier_ratio", "reg_pass", "reproj_median_px",
                                                  "line_recall", "anchors")}
        out[name] = res
        ok = [r for r in res.values() if (r.get("line_recall") or 0) >= 0.9
              and ((r.get("anchors") or {}).get("within_5px") or 0) >= 0.6]
        med = lambda key: float(np.median([r[key] or 0 for r in res.values()]))
        print(f"{name:28s} structurally correct {len(ok)}/{len(res)}  classify>=150 "
              f"{sum(r['classify_pass'] for r in res.values())}  reg>=400 {sum(r['reg_pass'] for r in res.values())}  "
              f"median classify {med('classify_inliers'):.0f}  reg {med('reg_inliers'):.0f}  "
              f"ratio {med('reg_inlier_ratio'):.2f}")
    dest = CV_DIR / "research_runs" / "phase1d" / "spec_feasibility_synthetic.json"
    dest.write_text(json.dumps(out, indent=1))
    print("wrote", dest)


def cmd_render(args):
    img, prov = write_reference(args.spec, args.out, typeface=args.typeface)
    print(json.dumps(prov, indent=1))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("render")
    r.add_argument("spec")
    r.add_argument("out")
    r.add_argument("--typeface", default=None, choices=sorted(TYPEFACES))
    sub.add_parser("feasibility")
    args = ap.parse_args()
    {"render": cmd_render, "feasibility": cmd_feasibility}[args.cmd](args)


if __name__ == "__main__":
    main()
