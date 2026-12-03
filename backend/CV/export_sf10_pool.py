#!/usr/bin/env python3
"""
Parallel SF10 Pool Crop Exporter (`backend/CV/export_sf10_pool.py`).

Exports all 8 field crops for each of the `pool_docs` listed in
`backend/CV/datasets/sf10_alignment_manifest.json` into
`backend/CV/datasets/sf10_pool/images/` and writes
`backend/CV/datasets/sf10_pool/labels.csv`.
"""

import argparse
import concurrent.futures
import csv
import json
import sys
import time
from pathlib import Path
from typing import Dict, List, Tuple

import cv2

CV_DIR = Path(__file__).resolve().parent
if str(CV_DIR) not in sys.path:
    sys.path.insert(0, str(CV_DIR))

from form137_ocr import (
    extract_region,
    load_image_as_cv2,
    load_regions,
    prepare_whole_image_multi_variant,
)

SF10_DIR = CV_DIR / "Images" / "sf10"
REGIONS_1994 = CV_DIR / "regions_1994.json"
REGIONS_1994_V2 = CV_DIR / "regions_1994_v2.json"
DATASETS_DIR = CV_DIR / "datasets"
MANIFEST_PATH = DATASETS_DIR / "sf10_alignment_manifest.json"
HOLDOUT_LABELS_PATH = DATASETS_DIR / "sf10_holdout" / "labels.csv"
POOL_DIR = DATASETS_DIR / "sf10_pool"

_WORKER_REGIONS: Dict[str, dict] = {}


def _get_regions(variant: str) -> dict:
    if variant not in _WORKER_REGIONS:
        reg_path = REGIONS_1994_V2 if variant == "1994_v2" else REGIONS_1994
        _WORKER_REGIONS[variant] = load_regions(str(reg_path))
    return _WORKER_REGIONS[variant]


def _export_one_doc(task: Tuple[str, str, str]) -> Tuple[str, List[dict]]:
    """Align one SF10 pool document against its winning variant and export 8 field crops."""
    doc_name, variant, images_dir_str = task
    img_path = SF10_DIR / doc_name
    if not img_path.is_file():
        raise FileNotFoundError(f"Missing pool image: {img_path}")

    win_reg = str(REGIONS_1994_V2 if variant == "1994_v2" else REGIONS_1994)
    raw = load_image_as_cv2(str(img_path))
    aligned, _, _ = prepare_whole_image_multi_variant(
        raw,
        regions_paths=[win_reg],
        apply_orientation_fix=True,
        image_path=str(img_path),
        use_alignment=True,
        reference_dir=str(SF10_DIR),
    )

    regions = _get_regions(variant)
    stem = Path(doc_name).stem
    images_dir = Path(images_dir_str)
    rows: List[dict] = []
    for field_name, region in regions.items():
        crop = extract_region(aligned, region)
        crop_filename = f"{stem}__{field_name}.png"
        cv2.imwrite(str(images_dir / crop_filename), crop)
        rows.append(
            {
                "crop_filename": crop_filename,
                "source_image": doc_name,
                "field_name": field_name,
                "data_type": region.get("data_type", ""),
                "variant": variant,
                "label": "",
            }
        )
    return doc_name, rows


def load_holdout_sources(holdout_csv: Path = HOLDOUT_LABELS_PATH) -> set:
    if not holdout_csv.is_file():
        return set()
    with open(holdout_csv, "r", encoding="utf-8", newline="") as f:
        return {
            (row.get("source_image") or "").strip()
            for row in csv.DictReader(f)
            if (row.get("source_image") or "").strip()
        }


def export_pool(
    manifest_path: Path = MANIFEST_PATH,
    pool_dir: Path = POOL_DIR,
    holdout_csv: Path = HOLDOUT_LABELS_PATH,
    max_workers: int = 4,
) -> dict:
    t0 = time.time()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    pool_docs: List[str] = list(manifest.get("pool_docs") or [])
    doc_variants: Dict[str, str] = dict(manifest.get("doc_variants") or {})

    holdout_sources = load_holdout_sources(holdout_csv)
    overlap = sorted(set(pool_docs) & holdout_sources)
    if overlap:
        raise RuntimeError(
            f"Holdout leakage detected between pool_docs and {holdout_csv}: {overlap}"
        )

    images_dir = pool_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    csv_path = pool_dir / "labels.csv"

    tasks = [
        (doc_name, doc_variants.get(doc_name, "1994_v1"), str(images_dir))
        for doc_name in pool_docs
    ]

    rows_by_doc: Dict[str, List[dict]] = {}
    print(
        f"Exporting {len(tasks)} pool documents using {max_workers} worker(s) -> {pool_dir}",
        flush=True,
    )
    with concurrent.futures.ProcessPoolExecutor(max_workers=max_workers) as executor:
        for idx, (doc_name, doc_rows) in enumerate(
            executor.map(_export_one_doc, tasks), start=1
        ):
            rows_by_doc[doc_name] = doc_rows
            if idx % 20 == 0 or idx == len(tasks):
                print(
                    f"  Exported {idx}/{len(tasks)} docs ({round(time.time() - t0, 1)}s)",
                    flush=True,
                )

    all_rows: List[dict] = []
    for doc_name in pool_docs:
        all_rows.extend(rows_by_doc[doc_name])

    fieldnames = [
        "crop_filename",
        "source_image",
        "field_name",
        "data_type",
        "variant",
        "label",
    ]
    with open(csv_path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(all_rows)

    elapsed = round(time.time() - t0, 2)
    return {
        "documents": len(pool_docs),
        "crops": len(all_rows),
        "holdout_overlap": len(overlap),
        "elapsed_sec": elapsed,
        "csv_path": str(csv_path),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Export SF10 pool crops in parallel.")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--manifest", type=Path, default=MANIFEST_PATH)
    parser.add_argument("--out-dir", type=Path, default=POOL_DIR)
    parser.add_argument("--holdout-csv", type=Path, default=HOLDOUT_LABELS_PATH)
    args = parser.parse_args()

    summary = export_pool(
        manifest_path=args.manifest,
        pool_dir=args.out_dir,
        holdout_csv=args.holdout_csv,
        max_workers=args.workers,
    )
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
