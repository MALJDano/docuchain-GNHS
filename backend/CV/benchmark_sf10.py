#!/usr/bin/env python3
"""
SF10 (1994-95 DECS Form 137-A) Baseline & Holdout Benchmark (`backend/CV/benchmark_sf10.py`).

Modes:
  - `--split sample20` (default): Deterministically samples 20 evenly spaced images
    across `backend/CV/Images/sf10/*.HEIC`, runs orientation-aware alignment against
    `regions_1994.json`, reports alignment/inlier statistics, and saves visual ROI
    overlay previews for inspection.
  - `--split holdout --labels <csv>`: Evaluates full extraction accuracy (CER, WER,
    Exact Match %, per-field metrics) against a verified ground-truth labels CSV.
"""

import argparse
import csv
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Dict, List

import cv2

CV_DIR = Path(__file__).resolve().parent
if str(CV_DIR) not in sys.path:
    sys.path.insert(0, str(CV_DIR))

from form137_ocr import (
    load_image_as_cv2,
    load_regions,
    prepare_whole_image_multi_variant,
)
from roi_preview import draw_regions

SF10_DIR = CV_DIR / "Images" / "sf10"
REGIONS_1994 = CV_DIR / "regions_1994.json"
REGIONS_1994_V2 = CV_DIR / "regions_1994_v2.json"


def select_evenly_spaced(files: List[Path], count: int = 20) -> List[Path]:
    """Deterministically picks `count` evenly spaced paths from a sorted list."""
    if len(files) <= count:
        return list(files)
    step = (len(files) - 1) / float(max(count - 1, 1))
    indices = [round(i * step) for i in range(count)]
    seen = set()
    selected = []
    for idx in indices:
        if idx not in seen:
            seen.add(idx)
            selected.append(files[idx])
    return selected


def run_alignment_benchmark(
    image_paths: List[Path],
    regions_path: Path = REGIONS_1994,
    preview_dir: Path = None,
    max_previews: int = 8,
) -> dict:
    """Runs orientation-aware alignment + ROI overlay preview generation on `image_paths`."""
    variant_paths = [str(regions_path)]
    if REGIONS_1994_V2.is_file() and str(REGIONS_1994_V2) not in variant_paths:
        variant_paths.append(str(REGIONS_1994_V2))
    regions_by_path = {p: load_regions(p) for p in variant_paths if Path(p).is_file()}
    if preview_dir is not None:
        preview_dir.mkdir(parents=True, exist_ok=True)

    records = []
    preview_candidates = []
    t0 = time.time()

    for img_path in image_paths:
        raw = load_image_as_cv2(str(img_path))
        h, w = raw.shape[:2]
        orig_aspect = "portrait" if h > w else "landscape"

        report = {}
        aligned, win_path, _ = prepare_whole_image_multi_variant(
            raw,
            regions_paths=variant_paths,
            apply_orientation_fix=True,
            image_path=str(img_path),
            use_alignment=True,
            reference_dir=str(SF10_DIR),
            report=report,
        )
        ok = bool(report.get("ok"))
        inliers = report.get("inliers") or 0
        rot_deg = int(report.get("rotation_deg") or 0)
        variant = "1994_v2" if "v2" in Path(win_path).name else "1994_v1"

        rec = {
            "filename": img_path.name,
            "orig_size": f"{w}x{h}",
            "orig_aspect": orig_aspect,
            "ok": ok,
            "variant": variant,
            "inliers": int(inliers),
            "rotation_deg": rot_deg,
            "detail": report.get("detail"),
        }
        records.append(rec)
        preview_candidates.append((rec, aligned, win_path))
        print(
            f"  [{img_path.name}] {orig_aspect:9s} ({w}x{h}) -> "
            f"{'OK' if ok else 'FAIL':4s} [{variant}] | inliers={inliers:4d} | rot={rot_deg:3d}deg"
        )

    # Save a balanced mix of previews: failed, v2 ok, portrait ok, landscape ok
    saved_previews = []
    if preview_dir is not None and preview_candidates:
        picked = []
        for want_fn in (
            lambda r: not r["ok"],
            lambda r: r["ok"] and r["variant"] == "1994_v2",
            lambda r: r["ok"] and r["orig_aspect"] == "portrait",
            lambda r: r["ok"] and r["orig_aspect"] == "landscape",
        ):
            for rec, img, wp in preview_candidates:
                if len(picked) >= max_previews:
                    break
                if want_fn(rec) and rec["filename"] not in {p[0]["filename"] for p in picked}:
                    picked.append((rec, img, wp))
                    if sum(1 for p in picked if want_fn(p[0])) >= 2:
                        break
        for rec, img, wp in preview_candidates:
            if len(picked) >= max_previews:
                break
            if rec["filename"] not in {p[0]["filename"] for p in picked}:
                picked.append((rec, img, wp))

        for rec, img, wp in picked:
            regs = regions_by_path.get(wp) or regions_by_path[variant_paths[0]]
            overlay = draw_regions(img, regs)
            oh, ow = overlay.shape[:2]
            y_start = 0.16 if rec["variant"] == "1994_v2" else 0.08
            y_end = 0.34 if rec["variant"] == "1994_v2" else 0.24
            crop = overlay[int(y_start * oh):int(y_end * oh), int(0.08 * ow):int(0.95 * ow)]
            out_path = preview_dir / f"preview_{Path(rec['filename']).stem}.jpg"
            cv2.imwrite(str(out_path), crop, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
            saved_previews.append(str(out_path))

    passed = [r for r in records if r["ok"]]
    failed = [r for r in records if not r["ok"]]
    non_ref_inliers = [r["inliers"] for r in records if r["inliers"] < 9999]
    rot_counts: Dict[str, int] = {}
    for r in records:
        k = str(r["rotation_deg"])
        rot_counts[k] = rot_counts.get(k, 0) + 1

    return {
        "total": len(records),
        "passed": len(passed),
        "failed": len(failed),
        "alignment_rate": round(100.0 * len(passed) / max(len(records), 1), 2),
        "median_inliers": int(statistics.median(non_ref_inliers)) if non_ref_inliers else 0,
        "min_inliers": int(min(non_ref_inliers)) if non_ref_inliers else 0,
        "max_inliers": int(max(non_ref_inliers)) if non_ref_inliers else 0,
        "rotation_counts": rot_counts,
        "failed_images": [r["filename"] for r in failed],
        "elapsed_sec": round(time.time() - t0, 2),
        "saved_previews": saved_previews,
        "records": records,
    }


def _levenshtein(a: str, b: str) -> int:
    if len(a) < len(b):
        return _levenshtein(b, a)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a):
        curr = [i + 1]
        for j, cb in enumerate(b):
            curr.append(min(prev[j + 1] + 1, curr[j] + 1, prev[j] + (ca != cb)))
        prev = curr
    return prev[-1]


def run_ocr_holdout_benchmark(
    labels_csv: Path,
    regions_path: Path = REGIONS_1994,
    enable_hwr: bool = True,
) -> dict:
    """Evaluates end-to-end OCR/HWR predictions against a verified labels CSV."""
    from form137_ocr import process_image

    rows_by_doc: Dict[str, Dict[str, str]] = {}
    with open(labels_csv, "r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            src = (row.get("source_image") or "").strip()
            field = (row.get("field_name") or "").strip()
            label = (row.get("label") or "").strip()
            if src and field and label:
                rows_by_doc.setdefault(src, {})[field] = label

    regions = load_regions(str(regions_path))
    total_fields = 0
    exact_matches = 0
    cer_sum = 0.0
    per_field = {}

    for doc_name, truth_fields in sorted(rows_by_doc.items()):
        img_path = SF10_DIR / doc_name
        if not img_path.is_file():
            continue
        res = process_image(
            str(img_path),
            regions=regions,
            regions_path=str(regions_path),
            enable_hwr=enable_hwr,
            reference_dir=str(SF10_DIR),
        )
        fields_out = res.get("fields", {})
        for fname, truth in truth_fields.items():
            pred = str((fields_out.get(fname) or {}).get("value") or "").strip()
            dist = _levenshtein(pred.upper(), truth.upper())
            cer = min(1.0, dist / float(max(len(truth), 1)))
            is_exact = pred.upper() == truth.upper()

            total_fields += 1
            exact_matches += int(is_exact)
            cer_sum += cer
            pf = per_field.setdefault(fname, {"n": 0, "exact": 0, "cer_sum": 0.0})
            pf["n"] += 1
            pf["exact"] += int(is_exact)
            pf["cer_sum"] += cer

    per_field_summary = {
        k: {
            "count": v["n"],
            "exact_match_pct": round(100.0 * v["exact"] / max(v["n"], 1), 2),
            "avg_cer_pct": round(100.0 * v["cer_sum"] / max(v["n"], 1), 2),
        }
        for k, v in sorted(per_field.items())
    }
    return {
        "documents": len(rows_by_doc),
        "fields_evaluated": total_fields,
        "exact_match_pct": round(100.0 * exact_matches / max(total_fields, 1), 2),
        "avg_cer_pct": round(100.0 * cer_sum / max(total_fields, 1), 2),
        "per_field": per_field_summary,
    }


def main():
    parser = argparse.ArgumentParser(description="Benchmark sf10 alignment and OCR.")
    parser.add_argument("--split", choices=("sample20", "holdout"), default="sample20")
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--preview-dir", type=Path, default=None)
    parser.add_argument("--output-json", type=Path, default=None)
    parser.add_argument("--labels", type=Path, default=None)
    parser.add_argument("--no-hwr", action="store_true")
    args = parser.parse_args()

    if args.split == "sample20":
        all_files = sorted(SF10_DIR.glob("*.HEIC"))
        sampled = select_evenly_spaced(all_files, count=args.count)
        print(f"Running alignment benchmark on {len(sampled)}/{len(all_files)} sf10 images...")
        summary = run_alignment_benchmark(
            sampled,
            regions_path=REGIONS_1994,
            preview_dir=args.preview_dir,
        )
    else:
        if not args.labels or not args.labels.is_file():
            raise SystemExit("--labels <csv> is required for --split holdout")
        summary = run_ocr_holdout_benchmark(
            args.labels,
            regions_path=REGIONS_1994,
            enable_hwr=not args.no_hwr,
        )

    if args.output_json:
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        with open(args.output_json, "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2)

    print("\nSummary:")
    printable = {k: v for k, v in summary.items() if k != "records"}
    print(json.dumps(printable, indent=2))


if __name__ == "__main__":
    main()
