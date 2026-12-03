#!/usr/bin/env python3
"""
Full 230-Image SF10 Alignment Catalog & Train/Holdout Crop Exporter
(`backend/CV/prepare_sf10_dataset.py`).

Processes all `.HEIC` photos in `backend/CV/Images/sf10/`:
  1. Runs orientation-aware alignment against `regions_1994.json`.
  2. Saves downscaled (1200x900) aligned full-page JPEGs for ALL valid aligned
     documents to `backend/CV/datasets/sf10_aligned_pages/` (used by Stage 1
     Layout/ROI Detector training across the entire valid dataset).
  3. Deterministically partitions valid aligned documents into:
     - `sf10_holdout/` (20 evenly spaced non-reference documents -> field crops + labels.csv)
     - `sf10_train/` (40 evenly spaced documents -> field crops + labels.csv)
     - `pool_docs` (remaining aligned documents available for Round 2 TrOCR expansion)
  4. Writes `backend/CV/datasets/sf10_alignment_manifest.json`.
"""

import argparse
import csv
import json
import sys
import time
from pathlib import Path
from typing import Dict, List

import cv2

CV_DIR = Path(__file__).resolve().parent
if str(CV_DIR) not in sys.path:
    sys.path.insert(0, str(CV_DIR))

from benchmark_sf10 import select_evenly_spaced
from form137_ocr import extract_region, load_image_as_cv2, load_regions, prepare_whole_image_multi_variant

SF10_DIR = CV_DIR / "Images" / "sf10"
REGIONS_1994 = CV_DIR / "regions_1994.json"
REGIONS_1994_V2 = CV_DIR / "regions_1994_v2.json"
DATASETS_DIR = CV_DIR / "datasets"
ALIGNED_PAGES_DIR = DATASETS_DIR / "sf10_aligned_pages"
TRAIN_DIR = DATASETS_DIR / "sf10_train"
HOLDOUT_DIR = DATASETS_DIR / "sf10_holdout"
MANIFEST_PATH = DATASETS_DIR / "sf10_alignment_manifest.json"
REF_FILENAMES = {"IMG_1782.HEIC", "IMG_1825.HEIC"}


def _write_crop_split(
    split_dir: Path,
    doc_names: List[str],
    aligned_paths: Dict[str, Path],
    doc_variants: Dict[str, str],
    regions_by_variant: Dict[str, dict],
):
    """Exports cropped field PNGs and a `labels.csv` template for a document split."""
    images_dir = split_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    csv_path = split_dir / "labels.csv"

    rows = []
    for doc_name in doc_names:
        page_img = cv2.imread(str(aligned_paths[doc_name]))
        if page_img is None:
            continue
        regions = regions_by_variant[doc_variants[doc_name]]
        stem = Path(doc_name).stem
        for field_name, region in regions.items():
            crop = extract_region(page_img, region)
            crop_filename = f"{stem}__{field_name}.png"
            cv2.imwrite(str(images_dir / crop_filename), crop)
            rows.append({
                "crop_filename": crop_filename,
                "source_image": doc_name,
                "field_name": field_name,
                "data_type": region.get("data_type", ""),
                "variant": doc_variants[doc_name],
                "label": "",
            })

    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=["crop_filename", "source_image", "field_name", "data_type", "variant", "label"]
        )
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def prepare_dataset(
    holdout_count: int = 20,
    train_count: int = 40,
    page_width: int = 1200,
    page_height: int = 900,
    skip_existing_pages: bool = True,
) -> dict:
    t0 = time.time()
    all_files = sorted(SF10_DIR.glob("*.HEIC"))
    variant_paths = [str(p) for p in (REGIONS_1994, REGIONS_1994_V2) if p.is_file()]
    regions_by_variant = {
        ("1994_v2" if "v2" in Path(vp).name else "1994_v1"): load_regions(vp)
        for vp in variant_paths
    }
    DATASETS_DIR.mkdir(parents=True, exist_ok=True)
    ALIGNED_PAGES_DIR.mkdir(parents=True, exist_ok=True)

    records = []
    aligned_docs: List[str] = []
    aligned_page_files: Dict[str, Path] = {}
    doc_variants: Dict[str, str] = {}
    failed_docs: List[str] = []

    print(f"Cataloging & aligning all {len(all_files)} sf10 images across {len(variant_paths)} 1994 variants...")
    for idx, img_path in enumerate(all_files, start=1):
        out_page = ALIGNED_PAGES_DIR / f"{img_path.stem}.jpg"
        raw = load_image_as_cv2(str(img_path))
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
        inliers = int(report.get("inliers") or 0)
        rot_deg = int(report.get("rotation_deg") or 0)
        variant = "1994_v2" if "v2" in Path(win_path).name else "1994_v1"

        if ok:
            if not (skip_existing_pages and out_page.is_file()):
                resized = cv2.resize(aligned, (page_width, page_height), interpolation=cv2.INTER_AREA)
                cv2.imwrite(str(out_page), resized, [int(cv2.IMWRITE_JPEG_QUALITY), 88])
            aligned_docs.append(img_path.name)
            aligned_page_files[img_path.name] = out_page
            doc_variants[img_path.name] = variant
        else:
            failed_docs.append(img_path.name)

        records.append({
            "filename": img_path.name,
            "ok": ok,
            "variant": variant if ok else None,
            "inliers": inliers,
            "rotation_deg": rot_deg,
            "detail": report.get("detail"),
            "split": None,
        })
        if idx % 25 == 0 or idx == len(all_files):
            print(f"  Processed {idx}/{len(all_files)} | aligned={len(aligned_docs)} | failed={len(failed_docs)}")

    # Partition valid aligned documents strictly at document level (keep refs out of holdout)
    non_ref_aligned = [Path(n) for n in aligned_docs if n not in REF_FILENAMES]
    holdout_names = [p.name for p in select_evenly_spaced(non_ref_aligned, count=holdout_count)]
    holdout_set = set(holdout_names)

    remaining_for_train = [Path(n) for n in aligned_docs if n not in holdout_set]
    train_names = [p.name for p in select_evenly_spaced(remaining_for_train, count=train_count)]
    for ref_fn in sorted(REF_FILENAMES):
        if ref_fn in aligned_docs and ref_fn not in train_names and train_names:
            for i, cand in enumerate(train_names):
                if cand not in REF_FILENAMES:
                    train_names[i] = ref_fn
                    break
    train_set = set(train_names)

    pool_names = [n for n in aligned_docs if n not in holdout_set and n not in train_set]

    for rec in records:
        fn = rec["filename"]
        if fn in holdout_set:
            rec["split"] = "holdout"
        elif fn in train_set:
            rec["split"] = "train"
        elif rec["ok"]:
            rec["split"] = "pool"
        else:
            rec["split"] = "rejected"

    holdout_full_paths: Dict[str, Path] = {}
    train_full_paths: Dict[str, Path] = {}
    full_crop_cache = DATASETS_DIR / "_tmp_full"
    full_crop_cache.mkdir(parents=True, exist_ok=True)
    for doc_name in holdout_names + train_names:
        raw = load_image_as_cv2(str(SF10_DIR / doc_name))
        win_var = doc_variants[doc_name]
        win_reg = str(REGIONS_1994_V2 if win_var == "1994_v2" else REGIONS_1994)
        aligned, _, _ = prepare_whole_image_multi_variant(
            raw,
            regions_paths=[win_reg],
            apply_orientation_fix=True,
            image_path=str(SF10_DIR / doc_name),
            use_alignment=True,
            reference_dir=str(SF10_DIR),
        )
        tmp_p = full_crop_cache / f"{Path(doc_name).stem}.png"
        cv2.imwrite(str(tmp_p), aligned)
        if doc_name in holdout_set:
            holdout_full_paths[doc_name] = tmp_p
        else:
            train_full_paths[doc_name] = tmp_p

    holdout_crops = _write_crop_split(HOLDOUT_DIR, holdout_names, holdout_full_paths, doc_variants, regions_by_variant)
    train_crops = _write_crop_split(TRAIN_DIR, train_names, train_full_paths, doc_variants, regions_by_variant)

    for p in full_crop_cache.glob("*.png"):
        p.unlink(missing_ok=True)
    try:
        full_crop_cache.rmdir()
    except OSError:
        pass

    v1_count = sum(1 for v in doc_variants.values() if v == "1994_v1")
    v2_count = sum(1 for v in doc_variants.values() if v == "1994_v2")
    manifest = {
        "total": len(all_files),
        "aligned": len(aligned_docs),
        "aligned_v1": v1_count,
        "aligned_v2": v2_count,
        "failed": len(failed_docs),
        "alignment_rate": round(100.0 * len(aligned_docs) / max(len(all_files), 1), 2),
        "train_docs": train_names,
        "holdout_docs": holdout_names,
        "pool_docs": pool_names,
        "doc_variants": doc_variants,
        "train_crops": train_crops,
        "holdout_crops": holdout_crops,
        "failed_images": failed_docs,
        "elapsed_sec": round(time.time() - t0, 2),
        "records": records,
    }
    with open(MANIFEST_PATH, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    return manifest


def main():
    parser = argparse.ArgumentParser(description="Catalog and export sf10 dataset splits.")
    parser.add_argument("--holdout-count", type=int, default=20)
    parser.add_argument("--train-count", type=int, default=40)
    args = parser.parse_args()

    manifest = prepare_dataset(
        holdout_count=args.holdout_count,
        train_count=args.train_count,
    )
    summary = {k: v for k, v in manifest.items() if k not in ("records", "train_docs", "holdout_docs", "pool_docs")}
    print("\nDataset Preparation Summary:")
    print(json.dumps(summary, indent=2))
    print(f"Manifest saved -> {MANIFEST_PATH}")


if __name__ == "__main__":
    main()
