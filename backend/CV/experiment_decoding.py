#!/usr/bin/env python3
"""
Phase 3 — Decoding Experiments
================================
Tests whether changing TrOCR's generation settings reduces hallucination
on numeric fields, measured against known ground truth.

The problem being tested: TrOCR's decoder carries a language prior from
handwritten-English training. On an isolated grade it produces words or
years instead of the number - observed outputs for real crops include
'talks' (true 83.20), '1981' (true 81), 'propaq' (true 81), '1983-30'
(true 83.20).

Configurations compared:
    baseline            current settings, greedy
    beam3 / beam5       beam search, otherwise unchanged
    constrained         decoder restricted to digits . - and space
    constrained_beam3   both

The constrained config makes alphabetic output structurally impossible
rather than merely unlikely, which is the point: a model that cannot emit
'talks' must emit digits or nothing.

IMPORTANT: this reports results, it does not adopt them. A configuration
should only go into the pipeline if it measurably beats baseline on this
set. Record the table, don't assume the outcome.

Usage:
    python experiment_decoding.py --crops-dir dataset/images
    python experiment_decoding.py --crops-dir dataset/images --field general_average
"""

import argparse
import json
import os
import sys

import cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Known correct values for the 5-document test set. Fields absent from a
# template are simply not listed - an absent field is not an OCR failure.
GROUND_TRUTH = {
    "IMG_0958": {"general_average": "82", "school_year": "2000-2001",
                  "lrn": "000000000001", "student_name": "SYNTHETIC, STUDENT ALPHA",
                  "school": "SYNTHETIC NATIONAL HIGH SCHOOL"},
    "IMG_0961": {"general_average": "83.20", "school_year": "2001-2002",
                  "student_name": "SYNTHETIC, STUDENT BRAVO",
                  "school": "SYNTHETIC SECONDARY SCHOOL"},
    "IMG_0965": {"general_average": "78.20", "school_year": "2002-2003",
                  "student_name": "SYNTHETIC, STUDENT CHARLIE",
                  "school": "SYNTHETIC NATIONAL HIGH SCHOOL"},
    "IMG_0971": {"general_average": "81", "school_year": "2003-04",
                  "student_name": "SYNTHETIC, STUDENT DELTA",
                  "school": "SYNTHETIC HIGH SCHOOL"},
    "IMG_0981": {"student_name": "SYNTHETIC, STUDENT ECHO",
                  "school_year": "2004-2005", "school": "SYNTHETIC ACADEMY"},
}

# Only numeric-ish fields are worth constraining; a name must be able to
# emit letters.
NUMERIC_FIELDS = {"general_average", "lrn"}

CONFIGS = [
    ("baseline",          dict()),
    ("beam3",             dict(num_beams=3)),
    ("beam5",             dict(num_beams=5)),
    ("constrained",       dict(constrain_numeric=True)),
    ("constrained_beam3", dict(constrain_numeric=True, num_beams=3)),
]


def score(predicted, expected):
    """exact / close / wrong, using character overlap for 'close'."""
    if predicted is None or predicted == "":
        return "empty"
    p, e = predicted.strip().lower(), expected.strip().lower()
    if p == e:
        return "exact"
    # crude similarity - enough to distinguish 'near miss' from 'nonsense'
    common = sum(1 for a, b in zip(p, e) if a == b)
    if common >= max(1, int(len(e) * 0.6)):
        return "close"
    return "wrong"


def main():
    parser = argparse.ArgumentParser(
        description="Compare TrOCR decoding configurations against ground truth."
    )
    parser.add_argument("--crops-dir", default="dataset/images",
                         help="Folder of crops named <image>__<field>.png")
    parser.add_argument("--field", default=None,
                         help="Only test this field (default: all numeric fields)")
    parser.add_argument("--model", default="microsoft/trocr-base-handwritten")
    parser.add_argument("-o", "--output", default="decoding_experiment.json")
    args = parser.parse_args()

    from hwr_trocr import run_hwr, FIELD_CLEANUP_TYPES

    fields = {args.field} if args.field else NUMERIC_FIELDS

    targets = []
    for stem, truth in GROUND_TRUTH.items():
        for field, expected in truth.items():
            if field not in fields:
                continue
            path = os.path.join(args.crops_dir, f"{stem}__{field}.png")
            if os.path.isfile(path):
                targets.append((stem, field, expected, path))

    if not targets:
        print(f"No matching crops found in {args.crops_dir}.")
        print("Generate them first with label_tool.py, and check the field name.")
        sys.exit(1)

    print(f"Testing {len(targets)} crop(s) across {len(CONFIGS)} configuration(s).")
    print("First run loads the model; constrained configs also scan the "
          "tokenizer vocabulary once.\n")

    results = []
    for stem, field, expected, path in targets:
        img = cv2.imread(path)
        if img is None:
            print(f"  could not read {path}, skipping")
            continue

        print(f"--- {stem} / {field} (expected {expected!r}) ---")
        for name, kwargs in CONFIGS:
            # Constraining a non-numeric field would be meaningless
            if kwargs.get("constrain_numeric") and field not in NUMERIC_FIELDS:
                continue
            try:
                r = run_hwr(img, model_name=args.model,
                             field_type=FIELD_CLEANUP_TYPES.get(field), **kwargs)
                verdict = score(r["value"], expected)
                print(f"  {name:18} raw={r['raw']!r:32} "
                      f"value={r['value']!r:14} {verdict}")
                results.append({
                    "image": stem, "field": field, "expected": expected,
                    "config": name, "raw": r["raw"], "value": r["value"],
                    "verdict": verdict,
                })
            except Exception as e:
                print(f"  {name:18} ERROR {e}")
                results.append({
                    "image": stem, "field": field, "expected": expected,
                    "config": name, "error": str(e), "verdict": "error",
                })
        print()

    # Summary per configuration
    print("=" * 62)
    print(f"{'config':20} {'exact':>6} {'close':>6} {'wrong':>6} {'empty':>6}")
    print("-" * 62)
    by_config = {}
    for r in results:
        by_config.setdefault(r["config"], []).append(r["verdict"])
    for name, _ in CONFIGS:
        v = by_config.get(name)
        if not v:
            continue
        print(f"{name:20} {v.count('exact'):>6} {v.count('close'):>6} "
              f"{v.count('wrong'):>6} {v.count('empty'):>6}")

    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    print(f"\nFull results -> {args.output}")
    print("\nAdopt a configuration only if it beats baseline here. If nothing "
          "improves, keep baseline and record that constrained decoding did "
          "not help - that is a valid result.")


if __name__ == "__main__":
    main()
