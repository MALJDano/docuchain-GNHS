#!/usr/bin/env python3
"""
Pre-fill SF10 crop labels using baseline TrOCR on CUDA.

Loads `microsoft/trocr-base-handwritten` on GPU, runs batched inference over all
cropped fields in `backend/CV/datasets/sf10_train/` and
`backend/CV/datasets/sf10_holdout/`, records predictions in a `baseline_pred`
column, and pre-fills `label` only where `label` is currently empty.
"""

import argparse
import csv
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional

import cv2
import torch
from PIL import Image
from transformers import TrOCRProcessor, VisionEncoderDecoderModel

CV_DIR = Path(__file__).resolve().parent
if str(CV_DIR) not in sys.path:
    sys.path.insert(0, str(CV_DIR))

from hwr_trocr import FIELD_CLEANUP_TYPES, clean_output, preprocess_handwritten

DEFAULT_MODEL = "microsoft/trocr-base-handwritten"
DEFAULT_DATASETS = [
    CV_DIR / "datasets" / "sf10_train",
    CV_DIR / "datasets" / "sf10_holdout",
]

FIELD_CLEANUP_MAP: Dict[str, str] = {
    **FIELD_CLEANUP_TYPES,
    "school": "text",
    "place_of_birth": "text",
    "sex": "text",
    "date_of_birth": "text",
}


def load_trocr_on_device(model_name: str, require_cuda: bool = True):
    """Load TrOCR processor and model onto CUDA (or CPU if allowed)."""
    cuda_ok = torch.cuda.is_available()
    if require_cuda and not cuda_ok:
        raise RuntimeError(
            "CUDA is not available. Run with backend/.venv-train/Scripts/python.exe "
            "or pass --allow-cpu."
        )
    device = torch.device("cuda" if cuda_ok else "cpu")
    if cuda_ok:
        print(f"Using CUDA device: {torch.cuda.get_device_name(0)}")
    else:
        print("WARNING: CUDA unavailable, falling back to CPU.")

    print(f"Loading model '{model_name}' on {device}...")
    processor = TrOCRProcessor.from_pretrained(model_name)
    model = VisionEncoderDecoderModel.from_pretrained(model_name).to(device)
    model.eval()
    return processor, model, device


def predict_batch(
    crops_bgr: List,
    processor: TrOCRProcessor,
    model: VisionEncoderDecoderModel,
    device: torch.device,
    max_new_tokens: int = 32,
    num_beams: int = 1,
) -> List[str]:
    """Preprocess BGR crops and decode raw TrOCR strings for a batch."""
    pil_images = []
    for bgr in crops_bgr:
        processed = preprocess_handwritten(bgr)
        rgb = cv2.cvtColor(processed, cv2.COLOR_BGR2RGB)
        pil_images.append(Image.fromarray(rgb))

    pixel_values = processor(images=pil_images, return_tensors="pt").pixel_values.to(device)
    gen_kwargs = {"max_new_tokens": max_new_tokens}
    if num_beams > 1:
        gen_kwargs["num_beams"] = num_beams

    with torch.no_grad():
        generated_ids = model.generate(pixel_values, **gen_kwargs)

    decoded = processor.batch_decode(generated_ids, skip_special_tokens=True)
    return [text.strip() for text in decoded]


def process_dataset(
    dataset_dir: Path,
    processor: TrOCRProcessor,
    model: VisionEncoderDecoderModel,
    device: torch.device,
    batch_size: int = 16,
    max_new_tokens: int = 32,
    num_beams: int = 1,
    dry_run: bool = False,
) -> dict:
    """Run TrOCR baseline inference across a dataset's labels.csv and update it."""
    labels_path = dataset_dir / "labels.csv"
    images_dir = dataset_dir / "images"
    if not labels_path.is_file():
        raise FileNotFoundError(f"labels.csv not found at {labels_path}")

    with open(labels_path, "r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)

    if "baseline_pred" not in fieldnames:
        fieldnames.append("baseline_pred")

    t0 = time.time()
    batch_indices: List[int] = []
    batch_crops: List = []
    missing_crops = 0
    inferred = 0

    def _flush_batch():
        nonlocal inferred
        if not batch_indices:
            return
        raw_preds = predict_batch(
            batch_crops,
            processor=processor,
            model=model,
            device=device,
            max_new_tokens=max_new_tokens,
            num_beams=num_beams,
        )
        for row_idx, raw in zip(batch_indices, raw_preds):
            row = rows[row_idx]
            field_name = (row.get("field_name") or "").strip()
            cleanup_type = FIELD_CLEANUP_MAP.get(field_name)
            cleaned = clean_output(raw, field_type=cleanup_type)
            row["baseline_pred"] = cleaned
            inferred += 1
        print(
            f"  [{dataset_dir.name}] inferred {inferred}/{len(rows)} "
            f"({round(time.time() - t0, 1)}s)",
            flush=True,
        )
        batch_indices.clear()
        batch_crops.clear()

    for idx, row in enumerate(rows):
        crop_filename = (row.get("crop_filename") or "").strip()
        crop_path = images_dir / crop_filename
        bgr = cv2.imread(str(crop_path)) if crop_path.is_file() else None
        if bgr is None:
            row["baseline_pred"] = ""
            missing_crops += 1
            continue
        batch_indices.append(idx)
        batch_crops.append(bgr)
        if len(batch_indices) >= batch_size:
            _flush_batch()

    _flush_batch()

    prefilled = 0
    preserved_existing = 0
    empty_preds = 0
    for row in rows:
        pred = (row.get("baseline_pred") or "").strip()
        if not pred:
            empty_preds += 1
        existing_label = (row.get("label") or "").strip()
        if existing_label:
            preserved_existing += 1
        else:
            row["label"] = pred
            prefilled += 1

    if not dry_run:
        with open(labels_path, "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

    elapsed = round(time.time() - t0, 2)
    return {
        "dataset": str(dataset_dir),
        "total_rows": len(rows),
        "inferred": inferred,
        "missing_crops": missing_crops,
        "prefilled_labels": prefilled,
        "preserved_existing": preserved_existing,
        "empty_preds": empty_preds,
        "elapsed_sec": elapsed,
        "dry_run": dry_run,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Pre-fill SF10 labels.csv with baseline TrOCR predictions on CUDA."
    )
    parser.add_argument(
        "datasets",
        nargs="*",
        type=Path,
        default=DEFAULT_DATASETS,
        help="Dataset directories containing images/ and labels.csv "
             "(default: sf10_train and sf10_holdout)",
    )
    parser.add_argument("--model", default=DEFAULT_MODEL, help="TrOCR model name or path")
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--max-new-tokens", type=int, default=32)
    parser.add_argument("--num-beams", type=int, default=1)
    parser.add_argument("--allow-cpu", action="store_true", help="Allow CPU fallback if CUDA unavailable")
    parser.add_argument("--dry-run", action="store_true", help="Run inference without modifying labels.csv")
    args = parser.parse_args(argv)

    processor, model, device = load_trocr_on_device(
        args.model, require_cuda=not args.allow_cpu
    )

    total_prefilled = 0
    total_rows = 0
    for ds_dir in args.datasets:
        summary = process_dataset(
            ds_dir,
            processor=processor,
            model=model,
            device=device,
            batch_size=args.batch_size,
            max_new_tokens=args.max_new_tokens,
            num_beams=args.num_beams,
            dry_run=args.dry_run,
        )
        total_prefilled += summary["prefilled_labels"]
        total_rows += summary["total_rows"]
        print(
            f"[{ds_dir.name}] rows={summary['total_rows']} | "
            f"inferred={summary['inferred']} | prefilled={summary['prefilled_labels']} | "
            f"preserved={summary['preserved_existing']} | missing={summary['missing_crops']} | "
            f"empty_preds={summary['empty_preds']} | time={summary['elapsed_sec']}s"
        )

    print(f"Total rows processed: {total_rows} | Total labels pre-filled: {total_prefilled}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
