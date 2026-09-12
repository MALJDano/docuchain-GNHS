#!/usr/bin/env python3
"""
Batch ROI Preview
==================
Generates a region-overlay preview for EVERY image in a folder at once,
so you can quickly flip through and spot which ones need per-image
coordinate adjustment - instead of running roi_preview.py one image at
a time.

Usage:
    python batch_preview.py ./images -r regions.json -o ./previews

Then open the ./previews folder in a file browser with thumbnail/gallery
view and quickly scan for boxes landing on the wrong content.
"""

import argparse
import os
import sys
from pathlib import Path

import cv2
import numpy as np

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:
    pass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from form137_ocr import load_image_as_cv2, find_images, load_regions, orient_image
from roi_preview import draw_regions


def main():
    parser = argparse.ArgumentParser(description="Preview ROI boxes on every image in a folder.")
    parser.add_argument("input_dir", help="Directory of images")
    parser.add_argument("-r", "--regions", required=True, help="Path to regions.json")
    parser.add_argument("-o", "--output-dir", required=True, help="Where to save preview images")
    parser.add_argument("--no-orientation-fix", action="store_true",
                         help="Skip orientation correction before drawing boxes")
    args = parser.parse_args()

    regions = load_regions(args.regions)
    image_paths = find_images(args.input_dir)

    if not image_paths:
        print(f"No matching images found in: {args.input_dir}")
        return

    os.makedirs(args.output_dir, exist_ok=True)
    print(f"Found {len(image_paths)} image(s). Generating previews...\n")

    for path in image_paths:
        stem = Path(path).stem
        try:
            img = load_image_as_cv2(path)
            if not args.no_orientation_fix:
                img = orient_image(img, regions_path=args.regions)
            preview = draw_regions(img, regions)
            out_path = os.path.join(args.output_dir, f"{stem}_preview.png")
            cv2.imwrite(out_path, preview)
            print(f"  Saved: {out_path}")
        except Exception as e:
            print(f"  ERROR on {path}: {e}")

    print(f"\nDone. Open {args.output_dir} in a file browser (thumbnail/gallery view)")
    print("and scan for boxes landing on the wrong content.")
    print("For any mismatched image, use calibrate_regions.py to fix it.")


if __name__ == "__main__":
    main()
