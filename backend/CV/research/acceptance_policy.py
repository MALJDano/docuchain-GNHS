"""
Registration acceptance-policy experiment (Phase 1D remediation) - ISOLATED.

Nothing here is imported by production code. It compares the current
inlier-count rule with multi-criteria policies that ADD evidence; the 150 /
400 inlier thresholds are kept, never lowered.

Features per registration (existing functions: phase1d_structure.match /
best_turn / structure_metrics, align_to_reference.homography_sanity):
    classify_inliers, reg_inliers, inlier_ratio, coverage_cells, coverage_hull,
    reproj_median_px, line_recall, line_precision, anchor_within_5px,
    anchor_median_px, ambiguity (second-best template / best).

Labels must be INDEPENDENT of the features:
    synthetic pages  -> true homography (truth/H_ref_to_photo), corner error;
    real dev pages   -> staff-annotated printed anchors (not available yet).

Data discipline (report section 7):
    calibrate on the development split only; the 97 previously evaluated
    photos are EXPLORATORY; the frozen final test set is evaluated once.

    python -m research.acceptance_policy synthetic --reference spec_same_typeface
    python -m research.acceptance_policy freeze-final-test
"""

import argparse
import json
import sys
from pathlib import Path

import cv2
import numpy as np

CV_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CV_DIR))
OUT = CV_DIR / "research_runs" / "phase1d"

# Candidate policies. P0 is today's rule. P1/P2 keep P0's inlier floors and
# add structural evidence; thresholds marked None are to be CALIBRATED on the
# development split (the values given are only starting points for the search).
POLICIES = {
    "P0_inliers_only": {"min_classify_inliers": 150, "min_reg_inliers": 400},
    "P1_inliers_plus_structure": {
        "min_classify_inliers": 150, "min_reg_inliers": 400,
        "min_inlier_ratio": 0.5, "min_coverage_cells": 0.5, "max_reproj_median_px": 2.5,
        "min_line_recall": 0.9, "min_anchor_within_5px": 0.6, "max_ambiguity": 0.5,
    },
    "P2_structure_with_registration_floor": {
        # classifier inlier count replaced by structural evidence; registration floor kept
        "min_classify_inliers": None, "min_reg_inliers": 400,
        "min_inlier_ratio": 0.5, "min_coverage_cells": 0.5, "max_reproj_median_px": 2.5,
        "min_line_recall": 0.9, "min_anchor_within_5px": 0.6, "max_ambiguity": 0.5,
    },
}


def decide(f, policy):
    """(accept: bool, reasons: list) for one feature dict under one policy."""
    checks = [
        ("min_classify_inliers", "classify_inliers", ">="), ("min_reg_inliers", "reg_inliers", ">="),
        ("min_inlier_ratio", "inlier_ratio", ">="), ("min_coverage_cells", "coverage_cells", ">="),
        ("max_reproj_median_px", "reproj_median_px", "<="), ("min_line_recall", "line_recall", ">="),
        ("min_anchor_within_5px", "anchor_within_5px", ">="), ("max_ambiguity", "ambiguity", "<="),
    ]
    reasons = []
    if not f.get("sane", False):
        reasons.append("homography failed sanity")
    for key, feat, op in checks:
        thr = policy.get(key)
        if thr is None:
            continue
        v = f.get(feat)
        if v is None or (op == ">=" and v < thr) or (op == "<=" and v > thr):
            reasons.append(f"{feat}={v} {'<' if op == '>=' else '>'} {thr}")
    return not reasons, reasons


def features(target_bgr, ref_gray, other_refs=None):
    """Features + (turns, H target->ref) using only existing matching/structure functions."""
    from align_to_reference import homography_sanity
    from research.phase1d_structure import (_coverage, anchors_from_lines, best_turn, line_mask,
                                            match, structure_metrics)
    ref_bgr = cv2.cvtColor(ref_gray, cv2.COLOR_GRAY2BGR)
    k, _, _, cls_inl, _, _ = best_turn(target_bgr, ref_bgr)
    others = [best_turn(target_bgr, o)[3] for o in (other_refs or [])]
    tgt = np.ascontiguousarray(np.rot90(target_bgr, k)) if k else target_bgr
    H, good, inl, pt, pr = match(tgt, ref_bgr, max_dim=1600, n_features=8000)
    f = {"turns": k, "classify_inliers": cls_inl, "reg_good": good, "reg_inliers": inl,
         "inlier_ratio": round(inl / good, 3) if good else 0.0,
         "ambiguity": round(max(others) / cls_inl, 3) if others and cls_inl else (0.0 if cls_inl else None)}
    f["sane"] = bool(H is not None and homography_sanity(H, tgt.shape)[0])
    if f["sane"]:
        ref_lines = line_mask(ref_bgr)
        sm, _ = structure_metrics(ref_gray, ref_lines, anchors_from_lines(ref_lines), tgt, H)
        proj = cv2.perspectiveTransform(pt.reshape(-1, 1, 2), H).reshape(-1, 2)
        cc, ch = _coverage(pr, ref_gray.shape)
        f.update({"reproj_median_px": round(float(np.median(np.hypot(*(proj - pr).T))), 2),
                  "coverage_cells": round(cc, 3), "coverage_hull": round(ch, 3),
                  "line_recall": sm["line_recall"], "line_precision": sm["line_precision"],
                  "anchor_within_5px": sm["anchors"]["within_5px"],
                  "anchor_median_px": sm["anchors"]["median_px"]})
    return f, k, (H if f["sane"] else None), tgt.shape


def spec_points(spec):
    """Evaluation points = corners of every field box and table block in the spec (where crops are taken)."""
    pts = []
    boxes = [f["box"] for f in spec.get("fields", [])] + [b["box"] for b in spec.get("academic_blocks", [])]
    for x1, y1, x2, y2 in boxes:
        pts += [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]
    return np.array(pts, float)


def synthetic_truth_error(truth, f_scale, k, tgt_shape_before_turn, H, points):
    """(max, median) error in reference px of our H against the TRUE homography at `points`."""
    from geometry import rot90_matrix
    if H is None:
        return None, None
    Ht = np.array(truth["H_ref_to_photo"], float)
    S = np.diag([f_scale, f_scale, 1.0])
    h0, w0 = tgt_shape_before_turn[:2]
    M = H @ rot90_matrix(k, w0, h0) @ S @ Ht
    Q = cv2.perspectiveTransform(points.reshape(-1, 1, 2), M).reshape(-1, 2)
    e = np.hypot(*(Q - points).T)
    return float(e.max()), float(np.median(e))


def cmd_synthetic(args):
    """Policy comparison on SYNTHETIC pages with true-homography labels (no student data)."""
    from research.structural_spec import render_spec, synthetic_t9_spec
    spec = synthetic_t9_spec()
    ref = render_spec(spec, typeface=args.typeface)
    ds = CV_DIR / "research_runs" / "datasets" / "synthetic_v1"
    rows = {}
    for p in sorted((ds / "pages").glob("*.jpg")):
        img = cv2.imread(str(p))
        s = 2000 / max(img.shape[:2])
        small = cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else img
        f, k, H, _ = features(small, ref)
        truth = json.loads((ds / "truth" / f"{p.stem}.json").read_text())
        err, med = synthetic_truth_error(truth, s if s < 1 else 1.0, k, small.shape, H, spec_points(spec))
        f["truth_max_error_px"] = None if err is None else round(err, 2)
        f["truth_median_error_px"] = None if med is None else round(med, 2)
        f["label_correct"] = err is not None and err <= args.max_error
        rows[p.stem] = f
    print(f"labels (true max error at field/table corners <= {args.max_error}px): "
          f"{sum(r['label_correct'] for r in rows.values())}/{len(rows)} correct registrations")
    summary = {}
    for name, pol in POLICIES.items():
        acc = {k: decide(r, pol)[0] for k, r in rows.items()}
        ta = sum(acc[k] and rows[k]["label_correct"] for k in rows)
        fa = sum(acc[k] and not rows[k]["label_correct"] for k in rows)
        fr = sum((not acc[k]) and rows[k]["label_correct"] for k in rows)
        summary[name] = {"true_accept": ta, "false_accept": fa, "false_reject": fr}
        print(f"  {name:38s} true accept {ta}  FALSE ACCEPT {fa}  false reject {fr}")
    struct_label = {k: (r.get("line_recall") or 0) >= 0.9 and (r.get("anchor_within_5px") or 0) >= 0.6
                    for k, r in rows.items()}
    agree = sum(struct_label[k] == rows[k]["label_correct"] for k in rows)
    print(f"  structural-check label agrees with true label on {agree}/{len(rows)} pages")
    out = OUT / f"acceptance_synthetic_{args.typeface}.json"
    out.write_text(json.dumps({"typeface": args.typeface, "max_error_px": args.max_error,
                               "rows": rows, "policies": POLICIES, "summary": summary}, indent=1))
    print("wrote", out)


def cmd_freeze_final_test(args):
    """
    Freeze the least-touched sessions as the candidate FINAL test set, without
    processing any image. Touched = any session that supplied the Phase 1D
    seed, a consensus member, an affinity sample, or the exploratory 97.
    """
    import hashlib
    from research.phase1d_structure import capture_sessions, load_inventory, split_sessions
    inv, metrics = load_inventory()
    sess = capture_sessions(inv, list(metrics))
    part = split_sessions(sess)
    meta = json.loads((OUT / "ref_p1_meta.json").read_text())
    aff = json.loads((OUT / "affinity_private.json").read_text())
    used = {meta["seed"]} | {m["anon_id"] for m in meta["members"]}
    used |= {k for ks in aff["picks"].values() for k in ks}
    touched_sessions = {sess[k] for k in used} | {sess[k] for k in metrics if part[k] == "test"}
    final = sorted(k for k in metrics if sess[k] not in touched_sessions)
    calib = sorted(k for k in metrics if part[k] == "dev" and k not in final)
    digest = hashlib.sha256(json.dumps(final).encode()).hexdigest()
    (OUT / "final_test_frozen_private.json").write_text(json.dumps({
        "frozen": "2026-12-01", "grouping": "capture session (gap <= 45 s) - PROXY for student",
        "sessions": sorted({sess[k] for k in final}), "anon_ids": final, "sha256": digest,
        "rule": "evaluate once, after policy and reference are fixed; never used for design",
        "calibration_dev_anon_ids": calib,
        "exploratory_anon_ids": sorted(k for k in metrics if part[k] == "test")}, indent=1))
    print(f"final test (untouched sessions): {len(final)} images in {len({sess[k] for k in final})} sessions; "
          f"calibration dev: {len(calib)}; exploratory: {sum(part[k] == 'test' for k in metrics)}; sha256 {digest[:16]}")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("synthetic")
    s.add_argument("--typeface", default="hershey_simplex")
    # Tolerance reused from the Phase 1C crop test (test_dual_resolution:
    # 0.002 x width + 4 px), i.e. 8 px in the 2000-px reference frame.
    s.add_argument("--max-error", type=float, default=8.0)
    sub.add_parser("freeze-final-test")
    args = ap.parse_args()
    {"synthetic": cmd_synthetic, "freeze-final-test": cmd_freeze_final_test}[args.cmd](args)


if __name__ == "__main__":
    main()
