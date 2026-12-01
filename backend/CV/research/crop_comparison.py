"""
Visual crop comparison artifacts (Phase 1C). SYNTHETIC datasets only.

For each page writes:
    overlay_<config>_<page>.png   photo (downscaled) with dual-resolution crop
                                  quads (green) and ground-truth quads (red)
    crops_<config>_<page>.png     per field: legacy Phase 0 crop vs
                                  dual-resolution crop, each labelled with its
                                  native pixel size (display-scaled to a common
                                  height for viewing)

Usage (render mode must be selected before modules are imported):
    python -m research.crop_comparison --dataset DS --out DIR [--render] [--pages synthetic_000,...]
"""

import argparse
import json
import os
import sys
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--render", action="store_true")
    ap.add_argument("--pages", default=None)
    args = ap.parse_args()
    if args.render:
        os.environ["RENDER"] = "1"
    else:
        os.environ.pop("RENDER", None)
    config = "render" if args.render else "local"

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import cv2
    import numpy as np
    from unittest.mock import patch
    import form137_ocr as f
    import geometry as G
    import hwr_trocr
    from research.benchmark import legacy_reference_frame_crops

    ds = Path(args.dataset)
    manifest = json.loads((ds / "manifest.json").read_text(encoding="utf-8"))
    if not manifest.get("synthetic"):
        sys.exit("crop_comparison only runs on synthetic datasets")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    regions_path = str(ds / manifest["regions"])
    regions = f.load_regions(regions_path)
    base_w, base_h = manifest.get("base_frame", [2000, 1500])
    pages = args.pages.split(",") if args.pages else manifest["pages"]

    empty = {"value": "", "raw": None, "confidence": None, "engine": "trocr",
             "engine_status": "unavailable", "error": "skipped for artifact generation",
             "confidence_source": None}
    summary = []
    for pid in pages:
        page = str(ds / "pages" / f"{pid}.jpg")
        truth = json.loads((ds / "truth" / f"{pid}.json").read_text(encoding="utf-8"))
        dual = {}
        with patch.object(f, "run_ocr", return_value={"value": "", "confidence": None}), \
                patch.object(f, "_is_tesseract_available", return_value=True), \
                patch.object(f, "get_easyocr_reader", return_value=None), \
                patch.object(hwr_trocr, "run_hwr", return_value=empty):
            res = f.process_image(page, {}, regions_path=regions_path, enable_hwr=False,
                                  reference_dir=str(ds), auto_restore=False, debug_crops=dual)
        legacy, legacy_rep, _ = legacy_reference_frame_crops(page, regions, regions_path, str(ds))

        photo = cv2.imread(page)
        s = 1400.0 / max(photo.shape[:2])
        vis = cv2.resize(photo, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        Hs = np.diag([s, s, 1.0])
        for name, reg in regions.items():
            q_true = G.apply(Hs @ np.array(truth["H_ref_to_photo"]), G.box_quad(G.region_box(reg, base_w, base_h)))
            cv2.polylines(vis, [np.int32(np.round(q_true))], True, (0, 0, 255), 2)
            meta = res["fields"].get(name, {}).get("crop")
            if meta:
                q = G.apply(Hs, meta["quad_source"])
                cv2.polylines(vis, [np.int32(np.round(q))], True, (0, 200, 0), 1)
        status = res["document"]["status"]
        cv2.putText(vis, f"{config}: {status}; green=dual-resolution crop, red=ground truth",
                    (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 255), 2)
        cv2.imwrite(str(out / f"overlay_{config}_{pid}.png"), vis)

        rows = []
        disp_h = 90
        for name in regions:
            tiles = []
            for label, crop in (("legacy", legacy.get(name)), ("dual-res", dual.get(name))):
                if crop is None or crop.size == 0:
                    tile = np.full((disp_h, 300, 3), 255, np.uint8)
                    txt = f"{label}: none"
                else:
                    h, w = crop.shape[:2]
                    tile = cv2.resize(crop, (max(1, int(w * disp_h / h)), disp_h),
                                      interpolation=cv2.INTER_NEAREST if h < disp_h else cv2.INTER_AREA)
                    txt = f"{label}: {w}x{h}px"
                tile = cv2.copyMakeBorder(tile, 24, 6, 6, 6, cv2.BORDER_CONSTANT, value=(255, 255, 255))
                cv2.putText(tile, f"{name} {txt}", (4, 17), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1)
                tiles.append(tile)
            width = sum(t.shape[1] for t in tiles)
            row = np.full((tiles[0].shape[0], max(width, 800), 3), 255, np.uint8)
            x = 0
            for t in tiles:
                row[:, x:x + t.shape[1]] = t[:, :min(t.shape[1], row.shape[1] - x)]
                x += t.shape[1]
            rows.append(row)
        W = max(r.shape[1] for r in rows)
        sheet = np.vstack([cv2.copyMakeBorder(r, 0, 0, 0, W - r.shape[1], cv2.BORDER_CONSTANT, value=(255, 255, 255))
                           for r in rows])
        cv2.imwrite(str(out / f"crops_{config}_{pid}.png"), sheet)
        summary.append({"page": pid, "config": config, "status": status,
                        "legacy_alignment_ok": legacy_rep.get("ok"),
                        "crops": {n: {"legacy_wh": None if legacy.get(n) is None else [legacy[n].shape[1], legacy[n].shape[0]],
                                      "dual_wh": None if dual.get(n) is None else [dual[n].shape[1], dual[n].shape[0]]}
                                  for n in regions}})
    (out / f"summary_{config}.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"wrote {len(pages)} page(s) to {out}")


if __name__ == "__main__":
    main()
