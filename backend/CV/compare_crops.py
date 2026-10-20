#!/usr/bin/env python3
"""
Crop Provenance Check
=======================
Answers one question: is the crop the PIPELINE feeds the model the same
crop the ACCURACY HARNESS measures on?

Why this exists
---------------
hwr_accuracy.py scores pre-cut PNGs sitting in dataset/images/, written
earlier by label_tool.py. form137_ocr.py cuts its own crop at run time
from the aligned page using regions_<year>.json. Nothing has ever checked
that those two agree.

They did not. Fine-tuned model ./eos_only read IMG_0958's general_average
as "82" (exact) from the dataset crop and "Age" - the tail of the printed
"General Average" label - from the pipeline crop. A per-field routing
decision had been made on the strength of the first number, which the
pipeline never reproduces.

An accuracy figure measured on crops the pipeline does not produce is not
an accuracy figure for the pipeline. Run this whenever regions files
change, or before trusting a model comparison.

Usage:
    python compare_crops.py images/2015/IMG_0958.HEIC \\
        -r regions_2015.json -f general_average -d dataset

    # check every field that has a saved dataset crop
    python compare_crops.py images/2015/IMG_0958.HEIC -r regions_2015.json -d dataset

    # test whether a DIFFERENT regions file is the one that matches
    python compare_crops.py images/2015/IMG_0958.HEIC \\
        -r regions_2015_tight.json -d dataset
"""

import argparse
import os
from pathlib import Path

import cv2
import numpy as np

from form137_ocr import (load_image_as_cv2, load_regions, prepare_whole_image,
                          extract_region)


def pipeline_crop(image_path, regions_path, field_name, reference_dir=None):
    """Reproduce exactly the crop process_image() hands to the model."""
    raw = load_image_as_cv2(image_path)
    page = prepare_whole_image(raw, regions_path=regions_path,
                                image_path=image_path,
                                reference_dir=reference_dir)
    regions = load_regions(regions_path)
    if field_name not in regions:
        raise KeyError(f"'{field_name}' is not defined in {regions_path}")
    return extract_region(page, regions[field_name])


def similarity(a, b):
    """
    Rough agreement between two crops, 0.0-1.0, after resizing to a common
    size. Deliberately crude: the question is "are these the same region of
    the page", not "are these pixel-identical". Compression and resampling
    guarantee they never are.
    """
    h, w = 64, 256
    ga = cv2.resize(cv2.cvtColor(a, cv2.COLOR_BGR2GRAY), (w, h))
    gb = cv2.resize(cv2.cvtColor(b, cv2.COLOR_BGR2GRAY), (w, h))
    ga = (ga - ga.mean()) / (ga.std() + 1e-6)
    gb = (gb - gb.mean()) / (gb.std() + 1e-6)
    return float((ga * gb).mean())


def side_by_side(pipe, saved, out_path):
    """Stack both crops with labels so the difference is visible at a glance."""
    width = max(pipe.shape[1], saved.shape[1])

    def pad(img, label):
        canvas = np.full((img.shape[0] + 22, width, 3), 255, np.uint8)
        canvas[22:22 + img.shape[0], :img.shape[1]] = img
        cv2.putText(canvas, label, (4, 15), cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                    (0, 0, 0), 1, cv2.LINE_AA)
        return canvas

    stacked = np.vstack([
        pad(pipe, f"PIPELINE  {pipe.shape[1]}x{pipe.shape[0]}  (what the model gets)"),
        pad(saved, f"DATASET   {saved.shape[1]}x{saved.shape[0]}  (what accuracy is measured on)"),
    ])
    cv2.imwrite(out_path, stacked)


def main():
    parser = argparse.ArgumentParser(
        description="Check the pipeline's crop against the saved dataset crop.")
    parser.add_argument("image", help="Source image (e.g. images/2015/IMG_0958.HEIC)")
    parser.add_argument("-r", "--regions", required=True, help="Regions JSON the pipeline uses")
    parser.add_argument("-d", "--dataset-dir", default="dataset",
                         help="Directory holding images/ of saved crops (default: %(default)s)")
    parser.add_argument("-f", "--field", help="Single field to check (default: all with a saved crop)")
    parser.add_argument("-o", "--output-dir", default="crop_check",
                         help="Where to write side-by-side comparisons (default: %(default)s)")
    parser.add_argument("--reference-dir", default=None,
                         help="Folder containing the regions file's _reference_image, "
                              "if it is not next to the target image. Without it "
                              "alignment silently skips and crops land differently.")
    parser.add_argument("--threshold", type=float, default=0.80,
                         help="Correlation below this is reported as a MISMATCH "
                              "(default: %(default)s)")
    args = parser.parse_args()

    stem = Path(args.image).stem
    saved_dir = os.path.join(args.dataset_dir, "images")
    if not os.path.isdir(saved_dir):
        print(f"Error: {saved_dir} not found. Point -d at the folder containing images/.")
        return

    fields = ([args.field] if args.field
              else sorted(load_regions(args.regions).keys()))

    os.makedirs(args.output_dir, exist_ok=True)
    print(f"Image:   {args.image}")
    print(f"Regions: {args.regions}\n")
    print(f"{'Field':<20} {'Pipeline':>12} {'Dataset':>12} {'Corr':>7}  Verdict")
    print("-" * 72)

    checked = mismatched = 0
    for field in fields:
        saved_path = os.path.join(saved_dir, f"{stem}__{field}.png")
        if not os.path.isfile(saved_path):
            continue  # no saved crop for this field; nothing to compare

        try:
            pipe = pipeline_crop(args.image, args.regions, field,
                                  reference_dir=args.reference_dir)
        except Exception as e:
            print(f"{field:<20} {'ERROR':>12} {'':>12} {'':>7}  {e}")
            continue

        saved = cv2.imread(saved_path)
        if saved is None:
            print(f"{field:<20} {'':>12} {'UNREADABLE':>12}")
            continue

        corr = similarity(pipe, saved)
        checked += 1
        ok = corr >= args.threshold
        if not ok:
            mismatched += 1

        out_path = os.path.join(args.output_dir, f"{stem}__{field}__compare.png")
        side_by_side(pipe, saved, out_path)

        print(f"{field:<20} {f'{pipe.shape[1]}x{pipe.shape[0]}':>12} "
              f"{f'{saved.shape[1]}x{saved.shape[0]}':>12} {corr:>7.2f}  "
              f"{'match' if ok else 'MISMATCH'}")

    print("-" * 72)
    if checked == 0:
        print(f"No saved crops found for '{stem}' in {saved_dir}.")
        return

    print(f"{checked} field(s) checked, {mismatched} mismatched.")
    print(f"Side-by-side images -> {args.output_dir}/\n")

    if mismatched:
        print("A mismatch means hwr_accuracy.py is scoring a different picture")
        print("than the pipeline produces, so its numbers do not describe the")
        print("pipeline. Look at the comparison images: if the pipeline crop")
        print("includes printed label text the dataset crop excludes, the")
        print("regions file needs tightening - or the dataset crops were cut")
        print("with a different regions file and should be regenerated with")
        print("label_tool.py using the one the pipeline actually uses.")
    else:
        print("Crops agree, so accuracy measured on dataset/ describes the")
        print("pipeline's behavior and model comparisons transfer.")


if __name__ == "__main__":
    main()
