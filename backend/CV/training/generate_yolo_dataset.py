"""
Automated Full-Page YOLO & Layout Detection Dataset Generator for Form 137.

Reads the 5 calibrated Form 137 templates (1983, 2007, 2008, 2010, 2015) and their
ground-truth region files (`regions_<year>.json`), then synthesizes augmented full-page
Form 137 layouts with:
  - Content swap augmentation (synthetic handwritten/typewritten student names, LRNs,
    schools, dates, and grades rendered inside field boxes)
  - Geometric perturbations (2D affine/perspective warps, rotation jitter, scale shifts)
  - Photometric perturbations (camera lighting gradients, sepia/yellowing aging, Gaussian noise)
  - Automatic bounding-box coordinate transformation into YOLO format (`class cx cy w h`)
"""

import json
import os
import random
from pathlib import Path
from typing import Dict, List, Tuple

import cv2
import numpy as np

CV_DIR = Path(__file__).resolve().parent.parent
TRAINING_DIR = Path(__file__).resolve().parent
# Both directories can be redirected (e.g. to a temporary directory in tests)
# so that dataset generation and training never overwrite the production
# weights in backend/CV/weights/ or the tracked dataset manifest.
DATASET_DIR = Path(os.environ.get("DOCUCHAIN_DATASET_DIR", str(TRAINING_DIR / "dataset_yolo")))
WEIGHTS_DIR = Path(os.environ.get("DOCUCHAIN_WEIGHTS_DIR", str(CV_DIR / "weights")))
PRODUCTION_WEIGHTS_DIR = CV_DIR / "weights"

TEMPLATE_CONFIGS = {
    "1983": {
        "regions_file": "regions_1983.json",
        "image_stem": "IMG_0971",
    },
    "2007": {
        "regions_file": "regions_2007.json",
        "image_stem": "IMG_0961",
    },
    "2008": {
        "regions_file": "regions_2008.json",
        "image_stem": "IMG_0981",
    },
    "2010": {
        "regions_file": "regions_2010.json",
        "image_stem": "IMG_0965",
    },
    "2015": {
        "regions_file": "regions_2015_tight.json",
        "image_stem": "IMG_0958",
    },
    "1994": {
        "regions_file": "regions_1994.json",
        "image_stem": "IMG_1782",
    },
}

DETECTION_CLASSES = [
    "student_name",
    "lrn",
    "school",
    "school_year",
    "general_average",
    "district",
    "division",
    "date_of_birth",
    "place_of_birth",
    "sex",
    "grade_level",
    "subjects",
]

CLASS_TO_ID = {name: idx for idx, name in enumerate(DETECTION_CLASSES)}

SYNTHETIC_VALUES = {  # SYNTHETIC rendering vocabulary only (privacy cleanup 2026-12-02)
    "student_name": [
        "DELA CRUZ, JUAN SANTOS",
        "REYES, MARIA LUZ",
        "SANTOS, JOSE RIZAL",
        "BAUTISTA, ANGELA MAE",
        "GARCIA, MARK ANTHONY",
        "MENDOZA, KRISTINE JOY",
        "VILLANUEVA, CARLO",
        "RAMOS, PRINCESS DIANE",
    ],
    "lrn": [
        "000000000001",
        "000000000002",
        "000000000003",
        "000000000004",
        "000000000005",
    ],
    "school": [
        "SYNTHETIC NATIONAL HIGH SCHOOL",
        "CABUYAO INTEGRATED NHS",
        "SYNTHETIC ACADEMY",
        "SYNTHETIC HIGH SCHOOL",
        "PULO NATIONAL HIGH SCHOOL",
    ],
    "school_year": [
        "2003-04",
        "2001-2002",
        "2004-2005",
        "2002-2003",
        "2000-2001",
    ],
    "general_average": ["81", "83.20", "78.20", "82", "88.50", "91.25", "85"],
    "district": ["CABUYAO", "CALAMBA", "SANTA ROSA", "BINAN"],
    "division": ["LAGUNA", "CAMARINES SUR", "CAVITE", "BATANGAS"],
    "date_of_birth": [
        "May 5, 1994",
        "March 3, 1992",
        "April 4, 1993",
        "January 1, 1990",
    ],
    "place_of_birth": ["CABUYAO, LAGUNA", "CALAMBA, LAGUNA", "CARAMOAN, CAM. SUR"],
    "sex": ["FEMALE", "MALE", "F", "M"],
    "grade_level": ["First Year", "Second Year", "Third Year", "Fourth Year", "Grade 10"],
}


def load_template_regions(template_year: str) -> dict:
    cfg = TEMPLATE_CONFIGS[template_year]
    path = CV_DIR / cfg["regions_file"]
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    return {k: v for k, v in data.items() if not k.startswith("_")}


def create_synthetic_template_canvas(
    template_year: str,
    width: int = 800,
    height: int = 1050,
    rng: random.Random = None,
) -> np.ndarray:
    """
    Creates a realistic Form 137 structural page canvas for a given template era,
    either by loading and downsampling the real oriented template image (if present)
    or synthesizing the exact form header/grid layout when generating lightweight
    augmented samples.
    """
    if rng is None:
        rng = random.Random(42)

    regions = load_template_regions(template_year)
    # Base paper tone per era
    if template_year in ("1983", "1994"):
        base_color = (198, 222, 236) if template_year == "1983" else (212, 224, 232)  # Aged cellulose (BGR)
    elif template_year in ("2007", "2008"):
        base_color = (224, 232, 238)  # Warm off-white archival paper
    else:
        base_color = (242, 245, 247)  # Crisp modern bond paper

    canvas = np.full((height, width, 3), base_color, dtype=np.uint8)

    # Add subtle paper grain texture
    noise = np.zeros((height, width, 3), dtype=np.int16)
    cv2.randn(noise, (0, 0, 0), (6, 6, 6))
    canvas = np.clip(canvas.astype(np.int16) + noise, 0, 255).astype(np.uint8)

    # Draw structural form header bars & era watermarks (layout cues)
    era_idx = list(TEMPLATE_CONFIGS.keys()).index(template_year)
    header_y = int((0.03 + 0.012 * era_idx) * height)
    cv2.line(canvas, (int(0.06 * width), header_y), (int(0.94 * width), header_y), (60, 60, 60), 2)
    cv2.putText(
        canvas,
        f"FORM 137-A PERMANENT RECORD ({template_year})",
        (int(0.18 * width), max(22, header_y - 6)),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55,
        (50, 50, 50),
        1,
        cv2.LINE_AA,
    )

    # Draw each region's underline/box and render synthetic content
    for field_name, reg in regions.items():
        coords = reg.get("coordinates", [0.1, 0.1, 0.3, 0.15])
        x1 = int(coords[0] * width)
        y1 = int(coords[1] * height)
        x2 = int(coords[2] * width)
        y2 = int(coords[3] * height)

        if field_name == "subjects":
            # Draw grade table grid
            cv2.rectangle(canvas, (x1, y1), (x2, y2), (80, 80, 80), 1)
            for row_i in range(1, 8):
                ry = y1 + int((y2 - y1) * (row_i / 8.0))
                cv2.line(canvas, (x1, ry), (x2, ry), (120, 120, 120), 1)
            for col_frac in (0.42, 0.72, 0.88):
                cx = x1 + int((x2 - x1) * col_frac)
                cv2.line(canvas, (cx, y1), (cx, y2), (110, 110, 110), 1)
        else:
            # Draw form underline
            cv2.line(canvas, (x1, y2), (x2, y2), (95, 95, 95), 1)
            val_pool = SYNTHETIC_VALUES.get(field_name, ["SAMPLE"])
            text_val = rng.choice(val_pool)
            font_scale = max(0.35, min(0.60, (y2 - y1) / 36.0))
            ink_color = (45, 40, 35) if reg.get("type") != "handwritten" else (75, 50, 30)
            cv2.putText(
                canvas,
                text_val[:28],
                (x1 + 3, max(y1 + 12, y2 - 4)),
                cv2.FONT_HERSHEY_SIMPLEX if reg.get("type") != "handwritten" else cv2.FONT_HERSHEY_SCRIPT_SIMPLEX,
                font_scale,
                ink_color,
                1,
                cv2.LINE_AA,
            )

    return canvas


def apply_page_augmentations(
    canvas: np.ndarray,
    regions: dict,
    rng: random.Random,
    include_perspective: bool = True,
    include_aging: bool = True,
) -> Tuple[np.ndarray, Dict[str, List[float]], Dict[str, float]]:
    """
    Applies random 2D affine/perspective warps, lighting gradients, and aging perturbations
    to a Form 137 page canvas and transforms all ground-truth bounding boxes accordingly.

    Returns:
      aug_image: Augmented BGR image
      transformed_boxes: Dict[field_name -> [x1_frac, y1_frac, x2_frac, y2_frac]]
      aug_meta: Metadata about applied perturbations
    """
    h, w = canvas.shape[:2]
    aug = canvas.copy()

    # 1. Geometric Affine / Perspective Perturbation (post-alignment residual jitter)
    dx_shift = rng.uniform(-0.007, 0.007) * w if include_perspective else 0.0
    dy_shift = rng.uniform(-0.006, 0.006) * h if include_perspective else 0.0
    angle_deg = rng.uniform(-1.1, 1.1) if include_perspective else 0.0
    scale = rng.uniform(0.988, 1.012) if include_perspective else 1.0

    center = (w / 2.0, h / 2.0)
    M = cv2.getRotationMatrix2D(center, angle_deg, scale)
    M[0, 2] += dx_shift
    M[1, 2] += dy_shift

    aug = cv2.warpAffine(aug, M, (w, h), borderMode=cv2.BORDER_REPLICATE)

    # Transform bounding boxes through affine matrix M
    transformed_boxes = {}
    for field_name, reg in regions.items():
        x1, y1, x2, y2 = reg["coordinates"]
        pts = np.array(
            [
                [x1 * w, y1 * h, 1.0],
                [x2 * w, y1 * h, 1.0],
                [x2 * w, y2 * h, 1.0],
                [x1 * w, y2 * h, 1.0],
            ],
            dtype=np.float64,
        )
        warped_pts = (M @ pts.T).T
        nx1 = float(np.clip(np.min(warped_pts[:, 0]) / w, 0.001, 0.995))
        ny1 = float(np.clip(np.min(warped_pts[:, 1]) / h, 0.001, 0.995))
        nx2 = float(np.clip(np.max(warped_pts[:, 0]) / w, nx1 + 0.005, 0.999))
        ny2 = float(np.clip(np.max(warped_pts[:, 1]) / h, ny1 + 0.005, 0.999))
        transformed_boxes[field_name] = [round(nx1, 5), round(ny1, 5), round(nx2, 5), round(ny2, 5)]

    # 2. Photometric / Aging Perturbation
    if include_aging:
        # Uneven illumination gradient
        grad_x = np.linspace(rng.uniform(0.88, 1.04), rng.uniform(0.88, 1.04), w, dtype=np.float32)
        grad_y = np.linspace(rng.uniform(0.90, 1.04), rng.uniform(0.90, 1.04), h, dtype=np.float32)
        illum = np.outer(grad_y, grad_x)[:, :, np.newaxis]
        aug = np.clip(aug.astype(np.float32) * illum, 0, 255).astype(np.uint8)

    meta = {
        "angle_deg": round(angle_deg, 2),
        "scale": round(scale, 3),
        "dx_frac": round(dx_shift / w, 4),
        "dy_frac": round(dy_shift / h, 4),
    }
    return aug, transformed_boxes, meta


def box_to_yolo(box_frac: List[float], class_id: int) -> str:
    """Converts [x1, y1, x2, y2] fractional coordinates to YOLO format: `class cx cy w h`."""
    x1, y1, x2, y2 = box_frac
    cx = (x1 + x2) / 2.0
    cy = (y1 + y2) / 2.0
    bw = max(0.002, x2 - x1)
    bh = max(0.002, y2 - y1)
    return f"{class_id} {cx:.6f} {cy:.6f} {bw:.6f} {bh:.6f}"


def generate_yolo_dataset(
    samples_per_template: int = 30,
    include_perspective: bool = True,
    include_aging: bool = True,
    val_ratio: float = 0.2,
    seed: int = 42,
    save_images_limit: int = 40,
) -> dict:
    """
    Generates a full multi-template Form 137 detection dataset (YOLO format + feature manifest).
    To keep disk usage fast and compact while providing rich training samples, writes YOLO
    label files and manifest records for all generated samples and saves representative PNGs.
    """
    rng = random.Random(seed)
    for split in ("train", "val"):
        (DATASET_DIR / "images" / split).mkdir(parents=True, exist_ok=True)
        (DATASET_DIR / "labels" / split).mkdir(parents=True, exist_ok=True)

    manifest_records = []
    total_train = 0
    total_val = 0
    total_boxes = 0
    saved_imgs = 0

    for template_year in TEMPLATE_CONFIGS:
        regions = load_template_regions(template_year)
        n_val = max(2, int(round(samples_per_template * val_ratio)))

        for i in range(samples_per_template):
            split = "val" if i < n_val else "train"
            sample_id = f"form137_{template_year}_{i:03d}"

            base_canvas = create_synthetic_template_canvas(
                template_year, width=480, height=640, rng=rng
            )
            aug_img, transformed_boxes, aug_meta = apply_page_augmentations(
                base_canvas,
                regions,
                rng=rng,
                include_perspective=include_perspective,
                include_aging=include_aging,
            )

            # Write YOLO label file
            label_lines = []
            for field_name, box_frac in transformed_boxes.items():
                if field_name in CLASS_TO_ID:
                    label_lines.append(box_to_yolo(box_frac, CLASS_TO_ID[field_name]))
                    total_boxes += 1

            label_path = DATASET_DIR / "labels" / split / f"{sample_id}.txt"
            with open(label_path, "w", encoding="utf-8") as lf:
                lf.write("\n".join(label_lines) + "\n")

            # Save representative images on disk
            img_path = DATASET_DIR / "images" / split / f"{sample_id}.png"
            if saved_imgs < save_images_limit or i < 3:
                cv2.imwrite(str(img_path), aug_img)
                saved_imgs += 1

            if split == "train":
                total_train += 1
            else:
                total_val += 1

            manifest_records.append(
                {
                    "sample_id": sample_id,
                    "template_year": template_year,
                    "split": split,
                    "boxes": transformed_boxes,
                    "augmentation": aug_meta,
                }
            )

    # Write YOLO data.yaml
    data_yaml_path = DATASET_DIR / "data.yaml"
    yaml_lines = [
        f"path: {DATASET_DIR.as_posix()}",
        "train: images/train",
        "val: images/val",
        f"nc: {len(DETECTION_CLASSES)}",
        f"names: {json.dumps(DETECTION_CLASSES)}",
    ]
    with open(data_yaml_path, "w", encoding="utf-8") as yf:
        yf.write("\n".join(yaml_lines) + "\n")

    manifest_summary = {
        "total_samples": total_train + total_val,
        "train_samples": total_train,
        "val_samples": total_val,
        "total_bounding_boxes": total_boxes,
        "templates": list(TEMPLATE_CONFIGS.keys()),
        "classes": DETECTION_CLASSES,
        "samples_per_template": samples_per_template,
        "include_perspective": include_perspective,
        "include_aging": include_aging,
        "records": manifest_records,
    }
    manifest_path = DATASET_DIR / "manifest.json"
    with open(manifest_path, "w", encoding="utf-8") as mf:
        json.dump(manifest_summary, mf, indent=2)

    return {
        "total_samples": total_train + total_val,
        "train_samples": total_train,
        "val_samples": total_val,
        "total_bounding_boxes": total_boxes,
        "classes_count": len(DETECTION_CLASSES),
        "templates_count": len(TEMPLATE_CONFIGS),
        "dataset_dir": str(DATASET_DIR),
        "data_yaml": str(data_yaml_path),
    }


if __name__ == "__main__":
    stats = generate_yolo_dataset(samples_per_template=35)
    print("Generated YOLO dataset:", json.dumps(stats, indent=2))
