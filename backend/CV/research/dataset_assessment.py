"""
Form 137 dataset assessment (LOCAL ONLY, authorized research processing).

Reads the private inventory written by the discovery step
(research_runs/dataset_inventory/inventory_private.json, git-ignored) and
measures, per unique image, geometric / photometric properties and the
production template classifier's evidence. No text of any field is read or
stored; Tesseract is used only for page-orientation detection (OSD).

Outputs (git-ignored, keyed by anonymous id only — no paths, no names):
    research_runs/dataset_inventory/metrics.jsonl
    research_runs/dataset_inventory/summary.json

    python -m research.dataset_assessment [--workers 4] [--limit N]
"""

import argparse
import json
import os
import sys
import time
from multiprocessing import Pool
from pathlib import Path

CV_DIR = Path(__file__).resolve().parents[1]
OUT = CV_DIR / "research_runs" / "dataset_inventory"
WORK_EDGE = 1600


def _load(path):
    import numpy as np
    from PIL import Image, ImageOps
    import pillow_heif
    pillow_heif.register_heif_opener()
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    s = WORK_EDGE / max(im.size)
    if s < 1:
        im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    import cv2
    return cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2BGR)


def _dhash(gray, size=8):
    import cv2
    import numpy as np
    small = cv2.resize(gray, (size + 1, size), interpolation=cv2.INTER_AREA)
    bits = (small[:, 1:] > small[:, :-1]).flatten()
    return int("".join("1" if b else "0" for b in bits), 2)


def _measure(rec):
    import cv2
    import numpy as np
    sys.path.insert(0, str(CV_DIR))
    out = {"anon_id": rec["anon_id"]}
    try:
        t = time.perf_counter()
        bgr = _load(str(CV_DIR.parent / rec["path"]))
        h, w = bgr.shape[:2]
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        out["pixel_orientation"] = "portrait" if h >= w else "landscape"

        # --- page boundary (largest bright region) ---
        blur = cv2.GaussianBlur(gray, (9, 9), 0)
        _, th = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        th = cv2.morphologyEx(th, cv2.MORPH_CLOSE, np.ones((25, 25), np.uint8))
        cnts, _ = cv2.findContours(th, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        page = max(cnts, key=cv2.contourArea) if cnts else None
        mask = np.zeros_like(gray)
        if page is not None:
            cv2.drawContours(mask, [page], -1, 255, -1)
            area = cv2.contourArea(page) / float(h * w)
            x, y, bw, bh = cv2.boundingRect(page)
            m = 0.005
            touches = int(x <= m * w) + int(y <= m * h) + int(x + bw >= (1 - m) * w) + int(y + bh >= (1 - m) * h)
            peri = cv2.arcLength(page, True)
            approx = cv2.approxPolyDP(page, 0.02 * peri, True)
            out.update(page_area_frac=round(area, 3), page_sides_touching_frame=touches,
                       page_quad_found=len(approx) == 4)
            if len(approx) == 4:
                pts = approx.reshape(4, 2).astype(float)
                angs = []
                for i in range(4):
                    a, b, c = pts[i - 1], pts[i], pts[(i + 1) % 4]
                    v1, v2 = a - b, c - b
                    cosang = np.dot(v1, v2) / (np.linalg.norm(v1) * np.linalg.norm(v2) + 1e-9)
                    angs.append(abs(np.degrees(np.arccos(np.clip(cosang, -1, 1))) - 90))
                out["quad_max_corner_angle_dev_deg"] = round(float(max(angs)), 1)
        else:
            mask[:] = 255
        inpage = mask > 0
        nonpage = ~inpage

        # --- sharpness ---
        out["laplacian_var"] = round(float(cv2.Laplacian(gray, cv2.CV_64F)[inpage].var()), 1)

        # --- illumination (background estimate) ---
        bg = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, np.ones((41, 41), np.uint8))
        bg = cv2.GaussianBlur(bg, (51, 51), 0)
        vals = bg[inpage]
        p5, p95 = np.percentile(vals, [5, 95])
        out["illum_p5_over_p95"] = round(float(p5 / max(p95, 1)), 3)
        out["paper_brightness_median"] = int(np.median(vals))

        # --- ink contrast (faded ink proxy) ---
        ink = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 31, 15) > 0
        ink &= inpage
        out["ink_ratio"] = round(float(ink.sum()) / max(int(inpage.sum()), 1), 4)
        if ink.any():
            out["ink_contrast"] = int(np.median(bg[ink].astype(int) - gray[ink].astype(int)))

        # --- red ink ---
        hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
        hh, ss, vv = hsv[..., 0], hsv[..., 1], hsv[..., 2]
        red = ((hh < 10) | (hh > 170)) & (ss > 90) & (vv > 70) & inpage
        out["red_ink_frac"] = round(float(red.sum()) / max(int(inpage.sum()), 1), 5)

        # --- skin-like pixels outside the page (hands) ---
        ycc = cv2.cvtColor(bgr, cv2.COLOR_BGR2YCrCb)
        skin = (ycc[..., 1] >= 135) & (ycc[..., 1] <= 180) & (ycc[..., 2] >= 85) & (ycc[..., 2] <= 135) & nonpage
        out["skin_like_frac_outside_page"] = round(float(skin.sum()) / float(h * w), 4)

        # --- table-line structure (layout descriptor) ---
        x0, y0, bw2, bh2 = cv2.boundingRect(page) if page is not None else (0, 0, w, h)
        crop = cv2.adaptiveThreshold(gray[y0:y0 + bh2, x0:x0 + bw2], 255, cv2.ADAPTIVE_THRESH_MEAN_C,
                                     cv2.THRESH_BINARY_INV, 25, 10)
        if bw2 > bh2:   # normalise to portrait for the descriptor
            crop = cv2.rotate(crop, cv2.ROTATE_90_CLOCKWISE)
        ch, cw = crop.shape
        hl = cv2.morphologyEx(crop, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(cw // 12, 10), 1)))
        vl = cv2.morphologyEx(crop, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(ch // 20, 10))))
        rp = cv2.resize(hl, (1, 64), interpolation=cv2.INTER_AREA).flatten().astype(float)
        cp = cv2.resize(vl, (64, 1), interpolation=cv2.INTER_AREA).flatten().astype(float)
        out["layout_desc"] = [round(v, 2) for v in np.concatenate([rp / (rp.max() + 1e-9), cp / (cp.max() + 1e-9)])]
        out["n_long_hlines"] = int(cv2.connectedComponentsWithStats(hl)[0] - 1)
        out["n_long_vlines"] = int(cv2.connectedComponentsWithStats(vl)[0] - 1)
        g2 = cv2.resize(gray[y0:y0 + bh2, x0:x0 + bw2], (256, 256), interpolation=cv2.INTER_AREA)
        out["dhash"] = _dhash(g2)
        out["dhash_r180"] = _dhash(cv2.rotate(g2, cv2.ROTATE_180))

        # --- orientation (Tesseract OSD; reads glyph orientation only) ---
        try:
            import pytesseract
            exe = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Tesseract-OCR", "tesseract.exe")
            if os.path.isfile(exe):
                pytesseract.pytesseract.tesseract_cmd = exe
            osd = pytesseract.image_to_osd(gray, output_type=pytesseract.Output.DICT, config="--psm 0")
            out["osd_rotate_deg"] = int(osd.get("rotate", 0))
            out["osd_conf"] = round(float(osd.get("orientation_conf", 0)), 2)
        except Exception as e:  # noqa: BLE001
            out["osd_error"] = type(e).__name__

        # --- page content + production template classifier evidence ---
        import template_selection as ts
        out["page_content"] = {k: v for k, v in ts.assess_page_content(bgr).items() if k != "thresholds"}
        cls = ts.classify_template(bgr)
        out["classifier"] = {"status": cls["status"], "template": cls["template"], "evidence": cls["evidence"]}
        out["seconds"] = round(time.perf_counter() - t, 2)
    except Exception as e:  # noqa: BLE001
        out["error"] = f"{type(e).__name__}"
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--group", default=None,
                    help="only measure inventory records of this group (e.g. sf10)")
    args = ap.parse_args()
    inv = json.loads((OUT / "inventory_private.json").read_text())
    if args.group:
        inv = [r for r in inv if r["group"] == args.group]
    seen, uniq = set(), []
    for r in sorted(inv, key=lambda r: r["anon_id"]):
        if r["sha256"] not in seen:
            seen.add(r["sha256"])
            uniq.append(r)
    if args.limit:
        uniq = uniq[: args.limit]
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    with Pool(args.workers) as pool, open(OUT / "metrics.jsonl", "w", encoding="utf-8") as fh:
        for i, m in enumerate(pool.imap_unordered(_measure, uniq), 1):
            fh.write(json.dumps(m) + "\n")
            if i % 25 == 0:
                print(f"{i}/{len(uniq)}", flush=True)
    print("done", len(uniq))


if __name__ == "__main__":
    main()
