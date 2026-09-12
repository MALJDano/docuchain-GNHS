#!/usr/bin/env python3
"""
Per-Image Region Calibration Tool
====================================
For images where the base regions.json doesn't land correctly (different
photo framing/zoom), this lets you nudge one field's box for ONE specific
image and re-preview quickly, instead of hand-editing JSON and re-running
roi_preview.py every time.

Saves the result as a separate override file (e.g. regions_IMG_0959.json)
so your base regions.json stays untouched - label_tool.py and
form137_ocr.py can then be pointed at the override file for that specific
image.

WORKFLOW:
    1. Run batch_preview.py first to see which images are mismatched.
    2. For a mismatched image, start from the base regions.json:

       python calibrate_regions.py IMG_0959.HEIC regions.json \\
           --field general_average --nudge -0.15 0.05 0 0 \\
           -o regions_IMG_0959.json

    3. Check the preview it saves (calibrate_preview.png). If still off,
       run again - pass -o the SAME file to keep refining it, and pass
       that file back in as the base to keep stacking nudges:

       python calibrate_regions.py IMG_0959.HEIC regions_IMG_0959.json \\
           --field general_average --nudge 0 -0.02 0 0 \\
           -o regions_IMG_0959.json

    4. Once it looks right, repeat for any other mismatched fields on
       that image (--field lrn, --field school_year, etc.) before
       running label_tool.py or form137_ocr.py with -r regions_IMG_0959.json
       for that image.

--nudge takes 4 numbers: dx1 dy1 dx2 dy2, added to the existing fractional
coordinates [x1, y1, x2, y2]. Small steps (0.01-0.05) at a time work best.
"""

import argparse
import json
import os
import sys

import cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from form137_ocr import load_image_as_cv2, orient_image, load_regions, load_region_metadata
from roi_preview import draw_regions


def main():
    parser = argparse.ArgumentParser(
        description="Nudge one field's region coordinates for a specific mismatched image."
    )
    parser.add_argument("image", help="Path to the specific image that needs adjustment")
    parser.add_argument("base_regions", help="Path to the regions.json to start from")
    parser.add_argument("--field", required=True, help="Name of the field to adjust")
    parser.add_argument("--nudge", nargs=4, type=float, metavar=("DX1", "DY1", "DX2", "DY2"),
                         default=[0, 0, 0, 0],
                         help="Amount to add to [x1,y1,x2,y2] (fractional, e.g. 0.02 -0.01 0 0)")
    parser.add_argument("-o", "--output", required=True,
                         help="Where to save the adjusted regions JSON (e.g. regions_IMG_0959.json)")
    parser.add_argument("--preview-output", default="calibrate_preview.png",
                         help="Where to save the visual preview (default: calibrate_preview.png)")
    parser.add_argument("--no-orientation-fix", action="store_true")
    args = parser.parse_args()

    regions = load_regions(args.base_regions)

    if args.field not in regions:
        print(f"Error: field '{args.field}' not found in {args.base_regions}.")
        print(f"Available fields: {list(regions.keys())}")
        return

    region = regions[args.field]
    if region.get("unit") != "fraction":
        print(f"Warning: field '{args.field}' doesn't use unit=fraction. "
              f"Nudging assumes fractional coordinates (0.0-1.0). Proceeding anyway.")

    x1, y1, x2, y2 = region["coordinates"]
    dx1, dy1, dx2, dy2 = args.nudge
    new_coords = [
        round(max(0.0, min(1.0, x1 + dx1)), 4),
        round(max(0.0, min(1.0, y1 + dy1)), 4),
        round(max(0.0, min(1.0, x2 + dx2)), 4),
        round(max(0.0, min(1.0, y2 + dy2)), 4),
    ]
    region["coordinates"] = new_coords
    regions[args.field] = region

    # Preserve any metadata (like "_fixed_rotation") from the base regions
    # file - load_regions() strips it out for iteration safety, so merge
    # it back in before writing the output file.
    output_data = dict(regions)
    output_data.update(load_region_metadata(args.base_regions))

    with open(args.output, "w", encoding="utf-8") as f:
        json.dump(output_data, f, indent=4)
    print(f"Saved updated regions -> {args.output}")
    print(f"  {args.field}: {new_coords}")

    img = load_image_as_cv2(args.image)
    if not args.no_orientation_fix:
        img = orient_image(img, regions_path=args.base_regions)
    preview = draw_regions(img, {args.field: region})
    cv2.imwrite(args.preview_output, preview)
    print(f"Preview saved -> {args.preview_output} (check this before nudging further)")


if __name__ == "__main__":
    main()
