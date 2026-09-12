#!/usr/bin/env python3
"""
ROI Preview Tool
================
Since interactive mouse-based ROI selection needs a GUI (not available in
headless/server environments), this tool does the reverse: you propose
coordinates in regions.json, and it draws them on the image so you can see
whether each box actually lands on the right field. Iterate on the JSON
until the boxes line up, then use those same regions.json with form137_ocr.py.

Usage:
    python roi_preview.py path/to/image.jpg regions.json -o preview.png
"""

import argparse
import os
import sys

import cv2

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:
    pass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from form137_ocr import load_image_as_cv2, load_regions, orient_image


def draw_regions(image, regions):
    h, w = image.shape[:2]
    out = image.copy()

    for i, (name, region) in enumerate(regions.items()):
        x1, y1, x2, y2 = region["coordinates"]
        if region.get("unit") == "fraction":
            x1, x2 = int(x1 * w), int(x2 * w)
            y1, y2 = int(y1 * h), int(y2 * h)
        else:
            x1, y1, x2, y2 = int(x1), int(y1), int(x2), int(y2)

        color = (0, 0, 255) if name == "general_average" else (0, 200, 0)
        cv2.rectangle(out, (x1, y1), (x2, y2), color, 4)
        cv2.putText(out, name, (x1, max(y1 - 10, 20)),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.2, color, 3)

    return out


def main():
    parser = argparse.ArgumentParser(description="Preview ROI boxes on a Form 137 image.")
    parser.add_argument("image", help="Path to a sample image")
    parser.add_argument("regions", help="Path to regions.json")
    parser.add_argument("-o", "--output", default="roi_preview.png",
                         help="Output preview image path")
    parser.add_argument("--no-orientation-fix", action="store_true",
                         help="Skip orientation correction before drawing boxes")
    args = parser.parse_args()

    regions = load_regions(args.regions)  # metadata keys like _fixed_rotation excluded

    image = load_image_as_cv2(args.image)
    if not args.no_orientation_fix:
        image = orient_image(image, regions_path=args.regions)
    preview = draw_regions(image, regions)
    cv2.imwrite(args.output, preview)
    print(f"Saved preview -> {args.output}")


if __name__ == "__main__":
    main()
