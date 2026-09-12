#!/usr/bin/env python3
"""
HWR Accuracy Evaluation
=========================
Runs TrOCR on every labeled crop in your dataset/labels.csv and compares
its prediction against the label you typed in, using the same CER/WER
metrics as ocr_accuracy.py (Character Error Rate / Word Error Rate).

This is how you answer "is this actually hitting 80%?" instead of
eyeballing results one at a time.

Usage:
    python hwr_accuracy.py ./dataset

Requires labels.csv to have the 'label' column filled in (rows with an
empty label are skipped - they're not ground truth yet).
"""

import argparse
import csv
import os
import re
from pathlib import Path

import cv2

try:
    import Levenshtein
    HAVE_LEVENSHTEIN = True
except ImportError:
    HAVE_LEVENSHTEIN = False


def edit_distance(a, b):
    if HAVE_LEVENSHTEIN:
        return Levenshtein.distance(a, b)
    if len(a) < len(b):
        a, b = b, a
    previous_row = range(len(b) + 1)
    for i, ca in enumerate(a, 1):
        current_row = [i]
        for j, cb in enumerate(b, 1):
            insertions = previous_row[j] + 1
            deletions = current_row[j - 1] + 1
            substitutions = previous_row[j - 1] + (ca != cb)
            current_row.append(min(insertions, deletions, substitutions))
        previous_row = current_row
    return previous_row[-1]


def normalize(text, ignore_case=True):
    text = text.strip()
    if ignore_case:
        text = text.lower()
    return re.sub(r"\s+", " ", text)


def compute_cer(ref, hyp):
    if len(ref) == 0:
        return 0.0 if len(hyp) == 0 else 1.0
    return edit_distance(ref, hyp) / len(ref)


def compute_wer(ref, hyp):
    ref_words, hyp_words = ref.split(), hyp.split()
    if len(ref_words) == 0:
        return 0.0 if len(hyp_words) == 0 else 1.0
    return edit_distance(ref_words, hyp_words) / len(ref_words)


def main():
    parser = argparse.ArgumentParser(
        description="Evaluate TrOCR accuracy against your labeled dataset."
    )
    parser.add_argument("dataset_dir", help="Directory containing images/ and labels.csv "
                                             "(the output of label_tool.py)")
    parser.add_argument("--by-field", action="store_true",
                         help="Break down accuracy per field name, not just overall")
    parser.add_argument("--model", default="microsoft/trocr-base-handwritten",
                         help="Model name (Hugging Face) or local path to a fine-tuned "
                              "checkpoint from finetune_trocr.py (default: %(default)s). "
                              "Run this once with the default and once with your "
                              "fine-tuned model's output dir to see if fine-tuning helped.")
    args = parser.parse_args()

    labels_path = os.path.join(args.dataset_dir, "labels.csv")
    images_dir = os.path.join(args.dataset_dir, "images")

    if not os.path.isfile(labels_path):
        print(f"Error: {labels_path} not found. Run label_tool.py first.")
        return

    from hwr_trocr import run_hwr  # imported here so this file can be listed without torch installed

    rows = []
    with open(labels_path, "r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["label"].strip():
                rows.append(row)

    if not rows:
        print("No labeled rows found (labels.csv 'label' column is empty). "
              "Fill in some labels first.")
        return

    if not HAVE_LEVENSHTEIN:
        print("Note: python-Levenshtein not installed, using slower pure-Python fallback.")
        print("Install with: pip install python-Levenshtein\n")

    print(f"Evaluating {len(rows)} labeled example(s)...\n")
    print(f"{'Crop':<40} {'Predicted':<20} {'Label':<20} {'CER':>7} {'Match':>7}")
    print("-" * 100)

    results = []
    for row in rows:
        crop_path = os.path.join(images_dir, row["crop_filename"])
        if not os.path.isfile(crop_path):
            print(f"  SKIPPED (crop file missing): {row['crop_filename']}")
            continue

        img = cv2.imread(crop_path)
        from hwr_trocr import FIELD_CLEANUP_TYPES
        hwr_result = run_hwr(img, model_name=args.model,
                              field_type=FIELD_CLEANUP_TYPES.get(row["field_name"]))
        prediction = hwr_result["value"]
        label = row["label"]

        ref = normalize(label)
        hyp = normalize(prediction)
        cer = compute_cer(ref, hyp)
        exact_match = ref == hyp

        results.append({
            "field": row["field_name"],
            "cer": cer,
            "wer": compute_wer(ref, hyp),
            "exact_match": exact_match,
        })

        print(f"{row['crop_filename']:<40} {prediction:<20} {label:<20} "
              f"{cer*100:6.1f}% {'YES' if exact_match else 'no':>7}")

    if not results:
        print("\nNo results to summarize.")
        return

    avg_cer = sum(r["cer"] for r in results) / len(results)
    avg_wer = sum(r["wer"] for r in results) / len(results)
    exact_match_rate = sum(1 for r in results if r["exact_match"]) / len(results)

    print("-" * 100)
    print(f"\nOVERALL ({len(results)} examples):")
    print(f"  Character accuracy (1 - CER): {(1 - avg_cer) * 100:.1f}%")
    print(f"  Word accuracy (1 - WER):      {(1 - avg_wer) * 100:.1f}%")
    print(f"  Exact match rate:              {exact_match_rate * 100:.1f}%")
    print(f"\n  (Your 80% target is most directly comparable to exact match rate")
    print(f"   or character accuracy, depending on how your rubric defines it.)")

    if args.by_field:
        print("\nBY FIELD:")
        fields = sorted(set(r["field"] for r in results))
        for field in fields:
            field_results = [r for r in results if r["field"] == field]
            f_cer = sum(r["cer"] for r in field_results) / len(field_results)
            f_exact = sum(1 for r in field_results if r["exact_match"]) / len(field_results)
            print(f"  {field:<20} n={len(field_results):<4} "
                  f"char_acc={(1-f_cer)*100:5.1f}%  exact_match={f_exact*100:5.1f}%")


if __name__ == "__main__":
    main()
