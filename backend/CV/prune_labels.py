#!/usr/bin/env python3
"""
Prune Dead Rows from labels.csv
=================================
Removes rows whose crop image is missing or blank, and optionally
restricts the file to one template's pages.

WHY
label_tool.py preserves existing rows on purpose, so a re-run never
throws away a label you typed. The cost is that rows written by an
earlier, buggier run survive too - including ones whose crop has since
been deleted or was solid black. Those rows are scored by
hwr_accuracy.py exactly like real ones, which is how a 94.8% result got
reported as 52%.

Dry run by default. Nothing is written unless you pass --apply, and
--apply keeps a .bak copy first.

Usage:
    python prune_labels.py ./dataset
    python prune_labels.py ./dataset --only IMG_0957 IMG_0958 IMG_0959 IMG_0960
    python prune_labels.py ./dataset --apply
"""

import argparse
import csv
import os
import shutil

import cv2


def main():
    p = argparse.ArgumentParser(description="Remove dead rows from labels.csv")
    p.add_argument("dataset_dir", help="Directory holding images/ and labels.csv")
    p.add_argument("--labels", default="labels.csv")
    p.add_argument("--only", nargs="*",
                   help="Keep only rows whose source_image starts with one of "
                        "these (e.g. the pages of the template you are "
                        "working on). Rows for other pages are removed from "
                        "the CSV; their crop files are left on disk.")
    p.add_argument("--apply", action="store_true",
                   help="Actually write the file (a .bak copy is kept)")
    a = p.parse_args()

    path = os.path.join(a.dataset_dir, a.labels)
    images = os.path.join(a.dataset_dir, "images")
    if not os.path.isfile(path):
        print(f"{path} not found."); return

    with open(path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        cols, rows = reader.fieldnames, list(reader)

    keep, drop = [], []
    for r in rows:
        name = r["crop_filename"]
        crop_path = os.path.join(images, name)
        labelled = bool((r.get("label") or "").strip())

        if not os.path.isfile(crop_path):
            drop.append((r, "crop file no longer exists", labelled)); continue
        img = cv2.imread(crop_path)
        if img is None:
            drop.append((r, "crop file unreadable", labelled)); continue
        if int(img.max()) < 12:
            drop.append((r, "crop is blank/black", labelled)); continue
        if a.only and not any(r["source_image"].startswith(s) for s in a.only):
            drop.append((r, "not in --only", labelled)); continue
        keep.append(r)

    print(f"{len(rows)} row(s): keeping {len(keep)}, removing {len(drop)}\n")
    for r, why, labelled in drop:
        mark = "  <- HAD A LABEL" if labelled else ""
        print(f"  remove  {r['crop_filename']:42} {why}{mark}")

    # Separate the two reasons. A dead crop's label describes nothing and
    # is no loss; an out-of-scope row's label is real work that will have
    # to be retyped. Reporting them together implied the second kind was
    # as disposable as the first.
    dead_lost = [d for d in drop if d[2] and d[1] != "not in --only"]
    scope_lost = [d for d in drop if d[2] and d[1] == "not in --only"]
    if dead_lost:
        print(f"\n  {len(dead_lost)} row(s) had a label but the crop behind "
              f"it is gone or blank, so the label describes nothing.")
    if scope_lost:
        print(f"\n  WARNING: {len(scope_lost)} row(s) being dropped by "
              f"--only have REAL labels against REAL crops. Nothing is wrong "
              f"with them; they are simply other pages. You will have to "
              f"retype them when you come back to those templates.")
        print(f"  To scope a measurement without losing them, leave --only "
              f"off here and filter at scoring time instead:")
        print(f"      python hwr_accuracy.py {a.dataset_dir} --source "
              f"{' '.join(a.only)} --by-field")

    if not a.apply:
        print(f"\nDry run. Re-run with --apply to write {path}.")
        return
    shutil.copy2(path, path + ".bak")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(keep)
    print(f"\nWrote {path} ({len(keep)} rows). Previous file: {path}.bak")


if __name__ == "__main__":
    main()
