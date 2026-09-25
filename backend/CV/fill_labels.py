#!/usr/bin/env python3
"""
Fill labels.csv from ground_truth.json
========================================
Populates the 'label' column for crops whose true value is already known
and verified, so the accuracy evaluation has something to score against
without re-typing values by hand.

Only fills rows it can match with confidence:
  - the source image must appear in ground_truth.json
  - the field must have a non-null verified value there

Everything else is left blank. A blank label means "not verified", which
both hwr_accuracy.py and finetune_trocr.py correctly skip - that is safer
than guessing, since a wrong label silently corrupts both evaluation and
training.

Existing non-empty labels are never overwritten: a human-entered value
outranks this file.

Usage:
    python fill_labels.py dataset
    python fill_labels.py dataset --dry-run
"""

import argparse
import csv
import json
import os
import sys


def main():
    parser = argparse.ArgumentParser(
        description="Fill labels.csv from verified ground truth."
    )
    parser.add_argument("dataset_dir", help="Folder containing labels.csv")
    parser.add_argument("--ground-truth", default="ground_truth.json")
    parser.add_argument("--dry-run", action="store_true",
                         help="Show what would change without writing")
    args = parser.parse_args()

    labels_path = os.path.join(args.dataset_dir, "labels.csv")
    if not os.path.isfile(labels_path):
        print(f"Error: {labels_path} not found. Run label_tool.py first.")
        sys.exit(1)
    if not os.path.isfile(args.ground_truth):
        print(f"Error: {args.ground_truth} not found.")
        sys.exit(1)

    truth = json.load(open(args.ground_truth, encoding="utf-8"))

    with open(labels_path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    filled = skipped_existing = no_truth = 0
    for row in rows:
        if row["label"].strip():
            skipped_existing += 1
            continue

        stem = os.path.splitext(row["source_image"])[0]
        record = truth.get(stem)
        if not record:
            no_truth += 1
            continue

        value = record.get(row["field_name"])
        if not value:
            # null means the field genuinely does not exist on that
            # template, or is blank on the paper - not a label to guess.
            no_truth += 1
            continue

        row["label"] = value
        filled += 1
        print(f"  {row['crop_filename']:42} -> {value!r}")

    print(f"\nfilled: {filled}   "
          f"already labelled: {skipped_existing}   "
          f"no verified truth: {no_truth}")

    if args.dry_run:
        print("\n(dry run - nothing written)")
        return

    if filled == 0:
        print("\nNothing to write.")
        return

    try:
        with open(labels_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(
                f, fieldnames=["crop_filename", "source_image",
                                "field_name", "label"])
            writer.writeheader()
            writer.writerows(rows)
    except PermissionError:
        print(f"\nERROR: could not write {labels_path} - it is likely open "
              f"in Excel. Close it and run this again.")
        sys.exit(1)

    print(f"\nWrote {labels_path}")
    print("\nNext:")
    print(f"  python hwr_accuracy.py {args.dataset_dir} --by-field "
          f"--model microsoft/trocr-base-handwritten")


if __name__ == "__main__":
    main()
