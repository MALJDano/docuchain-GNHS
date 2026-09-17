#!/usr/bin/env python3
"""
Labeling Tool for TrOCR Fine-Tuning Dataset
=============================================
Extracts crops of each handwritten field from your images, and generates a
CSV template you fill in with the correct text. This is the data collection
step for Option A (fine-tuning TrOCR on your own Form 137 handwriting).

WORKFLOW:
    1. Run this script -> it saves crops to dataset/images/ and a template
       to dataset/labels.csv
    2. Open dataset/images/ in a file browser (thumbnail view is easiest)
       and dataset/labels.csv in Excel/Google Sheets side by side
    3. For each row, look at the matching image filename, type what it
       actually says into the "label" column
    4. Leave rows blank if the field is illegible/torn/unclear - don't guess.
       A few genuinely unreadable examples are fine to skip; guessed labels
       will just teach the model to be confidently wrong.
    5. Save the CSV when done - this becomes the training data for
       finetune_trocr.py (next step, not included yet)

Usage:
    python label_tool.py ./images -r regions.json -o ./dataset
"""

import argparse
import csv
import glob
import os
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
    HEIC_SUPPORTED = True
except ImportError:
    HEIC_SUPPORTED = False

import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from form137_ocr import (
    load_image_as_cv2, find_images, load_regions, extract_region,
    preprocess_common, load_region_metadata,
)


def extract_crops_for_labeling(input_dir: str, regions_path: str, output_dir: str,
                                fields_filter: list = None, use_alignment: bool = True,
                                reference_dir: str = None):
    """
    Extract a crop for every handwritten field in every image, save to
    output_dir/images/, and write/merge a labels.csv template alongside it.

    If labels.csv already exists (e.g. from running this on a different
    version/folder earlier), existing rows and any labels you've already
    filled in are PRESERVED. New rows are added for crops not already
    present. Re-cropping an image that's already in labels.csv will
    overwrite its crop image (in case coordinates changed) but will NOT
    touch its existing label.
    """
    regions = load_regions(regions_path)
    handwritten_fields = {
        name: r for name, r in regions.items()
        if r.get("type") == "handwritten" and (fields_filter is None or name in fields_filter)
    }

    if not handwritten_fields:
        print("No handwritten-type fields found in regions.json (or none matched --fields).")
        return

    # Accept either a folder or a single image file, so one problem image
    # can be re-cropped without reprocessing its whole template folder.
    if os.path.isfile(input_dir):
        image_paths = [input_dir]
        input_dir = os.path.dirname(os.path.abspath(input_dir))
    else:
        image_paths = find_images(input_dir)
    if not image_paths:
        print(f"No matching images found in: {input_dir}")
        return

    images_out = os.path.join(output_dir, "images")
    os.makedirs(images_out, exist_ok=True)

    csv_path = os.path.join(output_dir, "labels.csv")

    # Fail fast if the CSV is locked (e.g. open in Excel) rather than
    # re-cropping everything first only to fail at the very end.
    if os.path.isfile(csv_path):
        try:
            with open(csv_path, "a", encoding="utf-8"):
                pass
        except PermissionError:
            print(f"ERROR: {csv_path} appears to be open in another program "
                  f"(Excel, Google Sheets, etc.). Close it completely and try again.")
            return

    # Load existing rows (if any) so we don't lose labels already filled in.
    existing_rows = {}
    if os.path.isfile(csv_path):
        with open(csv_path, "r", newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                existing_rows[row["crop_filename"]] = row
        print(f"Found existing labels.csv with {len(existing_rows)} row(s) - "
              f"existing labels will be preserved.\n")

    print(f"Found {len(image_paths)} image(s), {len(handwritten_fields)} handwritten field(s).")
    print(f"Extracting {len(image_paths) * len(handwritten_fields)} crop(s)...\n")

    # If the regions file names a reference image (the one it was
    # calibrated against), align every other image to it so the same
    # coordinates apply. See align_to_reference.py for limits.
    reference_img = None
    ref_path = load_region_metadata(regions_path).get("_reference_image")
    if ref_path and use_alignment:
        # Try, in order: as given; next to the regions file; inside the
        # input folder (the usual case - the reference is just one of the
        # images being processed).
        candidates = [ref_path,
                      os.path.join(os.path.dirname(os.path.abspath(regions_path)), ref_path),
                      os.path.join(input_dir, ref_path)]
        # Same lookup as the main pipeline: allow references to live in a
        # separate folder (possibly with template subfolders) so crops
        # generated here match what export_form137.py produces. Without
        # this, label_tool silently skipped alignment and produced
        # different crops than the pipeline for the same image.
        if reference_dir:
            candidates.append(os.path.join(reference_dir, ref_path))
            try:
                for sub in os.listdir(reference_dir):
                    subpath = os.path.join(reference_dir, sub)
                    if os.path.isdir(subpath):
                        candidates.append(os.path.join(subpath, ref_path))
            except OSError:
                pass
        found = next((c for c in candidates if os.path.isfile(c)), None)
        if found:
            from form137_ocr import orient_image
            reference_img = orient_image(load_image_as_cv2(found), regions_path=regions_path)
            print(f"Aligning images to reference: {os.path.basename(found)}\n")
        else:
            print(f"WARNING: _reference_image '{ref_path}' not found in the input "
                  f"folder or next to the regions file - skipping alignment.\n")

    for img_path in image_paths:
        stem = Path(img_path).stem
        try:
            raw = load_image_as_cv2(img_path)
            # Use color (not grayscale) - TrOCR performs better on
            # natural-looking color crops. orient_image applies this
            # regions file's "_fixed_rotation" if present (deterministic,
            # same result on every machine), else falls back to automatic
            # OSD-based orientation detection.
            from form137_ocr import orient_image
            oriented = orient_image(raw, regions_path=regions_path)

            if reference_img is not None:
                # Skip alignment when this IS the reference image. Warping
                # the reference to itself should be a no-op, but RANSAC
                # samples randomly, so it actually introduces a small random
                # perturbation that shifts crops between otherwise identical
                # runs. (Observed: the same crop read as '1981' on one run
                # and 'propaq' on the next.) Skipping is both correct and
                # faster.
                if os.path.basename(img_path) == os.path.basename(found):
                    pass
                else:
                    from align_to_reference import align_to_reference
                    oriented, inliers, ok = align_to_reference(oriented, reference_img)
                    if not ok:
                        print(f"  ALIGN FAILED ({inliers} inliers): {os.path.basename(img_path)} "
                              f"- crops for this image are likely wrong, calibrate it manually")
        except Exception as e:
            print(f"  SKIPPED {img_path}: failed to load/orient ({e})")
            continue

        for field_name, region in handwritten_fields.items():
            try:
                crop = extract_region(oriented, region)
                crop_filename = f"{stem}__{field_name}.png"
                crop_path = os.path.join(images_out, crop_filename)
                cv2.imwrite(crop_path, crop)

                if crop_filename in existing_rows:
                    # Keep the existing row (preserves any label already typed in).
                    pass
                else:
                    existing_rows[crop_filename] = {
                        "crop_filename": crop_filename,
                        "source_image": os.path.basename(img_path),
                        "field_name": field_name,
                        "label": "",
                    }
            except Exception as e:
                print(f"  ERROR cropping {field_name} from {img_path}: {e}")

        print(f"  Processed: {os.path.basename(img_path)}")

    try:
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=["crop_filename", "source_image", "field_name", "label"])
            writer.writeheader()
            for row in existing_rows.values():
                writer.writerow(row)
    except PermissionError:
        print(f"\nERROR: could not write to {csv_path} - it's likely open in Excel, "
              f"Google Sheets, or another program. Close it completely and run this "
              f"command again. (The crops above extracted fine - only the CSV write "
              f"failed, so nothing is lost, just re-run.)")
        return

    print(f"\nDone. {len(existing_rows)} total crop(s) in dataset: {images_out}")
    print(f"Label template saved to: {csv_path}")
    print("\nNext: open the images folder and labels.csv side by side, fill in")
    print("the 'label' column with the correct text for each crop, then save.")


def main():
    parser = argparse.ArgumentParser(
        description="Extract handwritten field crops + label template for TrOCR fine-tuning."
    )
    parser.add_argument("input_dir", help="Directory containing Form 137 images")
    parser.add_argument("-r", "--regions", required=True, help="Path to regions.json")
    parser.add_argument("-o", "--output-dir", required=True,
                         help="Output directory (will contain images/ and labels.csv)")
    parser.add_argument("--reference-dir", default=None,
                         help="Folder to search for the regions file's _reference_image "
                              "(may have template subfolders). Use the same value as "
                              "export_form137.py so crops match the pipeline.")
    parser.add_argument("--no-align", action="store_true",
                         help="Disable auto-alignment to the regions file's "
                              "_reference_image, even if one is set.")
    parser.add_argument("--fields", nargs="*", default=None,
                         help="Optional: only extract these field names (default: all "
                              "handwritten fields in regions.json)")
    args = parser.parse_args()

    if not os.path.isdir(args.input_dir) and not os.path.isfile(args.input_dir):
        print(f"Error: '{args.input_dir}' is not a valid file or directory.")
        return
    if not os.path.isfile(args.regions):
        print(f"Error: regions file '{args.regions}' not found.")
        return
    if not HEIC_SUPPORTED:
        print("Note: pillow-heif not installed, .HEIC files will fail to load.")
        print("Install with: pip install pillow-heif\n")

    extract_crops_for_labeling(args.input_dir, args.regions, args.output_dir,
                                fields_filter=args.fields,
                                use_alignment=not args.no_align,
                                reference_dir=args.reference_dir)


if __name__ == "__main__":
    main()
