"""Synthetic evaluation pages + OCR / alignment / boundary validation for the
reconstructed 1994-95 DECS Form 137-A template.

PRIVACY: every value written on a page is invented here from a fixed seed
(random syllables, numbers, dates). No real record, no photograph (Class A or
Class B), and nothing from Form137-*-Template.xlsx is read. The only image
input is the reconstructed blank rendered from the generated PDF.

    python synth_eval_1994.py generate --out DIR [--pages 6] [--seed 1994]
    python synth_eval_1994.py evaluate --out DIR [--report report.json]

generate writes, per page:  page_NN.png (degraded "photo/scan"),
                            page_NN_clean.png (fill in the reference frame, no degradation),
                            page_NN.json (ground truth: values, ink boxes, true homography)
evaluate measures:
  * alignment   - align_to_reference.estimate_alignment (the pipeline's own ORB+RANSAC);
                  error of every region centre after registration vs. the true homography, in mm
  * boundaries  - share of each field's ink that falls inside its region box (clean page)
  * OCR         - Tesseract per region on (a) the clean page and (b) the registered degraded
                  page, using the regions file's psm/whitelist hints; exact match + CER
  * all of the above split by section and by short rows (region height <= 4.5 mm)
"""
import argparse
import json
import math
import random
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
CV = HERE.parent
sys.path.insert(0, str(CV))

REGIONS_FILE = CV / "regions_1994_reconstructed.json"
REF_PNG = HERE / "Form137-A_1994-95_Reconstructed_reference.png"
HAND_FONTS = sorted((CV / "fonts").glob("*.ttf"))
TYPED_FONT = HERE / "fonts" / "texgyreschola-regular.ttf"
SHORT_MM = 4.5

SYL = ["ba", "ca", "da", "la", "ma", "na", "pa", "ra", "sa", "ta", "be", "de", "le", "me", "ne", "re", "se", "te",
       "bi", "di", "li", "mi", "ni", "ri", "si", "ti", "bo", "do", "lo", "mo", "no", "ro", "so", "to", "lu", "mu",
       "nu", "ru", "su", "tu", "an", "en", "in", "on", "al", "el", "ar", "or"]
SUBJECTS = ["English", "Filipino", "Mathematics", "Science", "Social Studies", "P.E.H.M.", "Values Ed.",
            "T.H.E.", "Citizenship", "Algebra", "Geometry", "Biology", "Chemistry", "Physics", "Economics"]
MONTHS = ["Jan.", "Feb.", "Mar.", "Apr.", "May", "June", "July", "Aug.", "Sept.", "Oct.", "Nov.", "Dec."]


# ----------------------------------------------------------------------------- values
def word(rng, n=None):
    n = n or rng.randint(2, 3)
    return "".join(rng.choice(SYL) for _ in range(n)).capitalize()


def value_for(key, dtype, rng):
    last = key.split(".")[-1]
    if dtype == "name":
        return f"{word(rng)} {word(rng)}" if key != "I.name" else f"{word(rng)}, {word(rng)} {word(rng, 1)[0]}."
    if dtype == "date":
        return f"{rng.choice(MONTHS)} {rng.randint(1, 28)}, 19{rng.randint(50, 81)}"
    if dtype == "sex":
        return rng.choice(["Male", "Female"])
    if dtype == "school":
        return f"{word(rng)} High School"
    if dtype == "place":
        return word(rng)
    if dtype == "grade":
        return str(rng.randint(75, 98))
    if dtype == "school_year":
        return str(rng.randint(90, 95))
    if dtype == "decimal":
        return str(rng.choice([1, 2, 3, 5, 6, 7])) if last in ("units", "periods_per_wk") else str(rng.randint(10, 199))
    if last == "subject":
        return rng.choice(SUBJECTS)
    if key.startswith("V."):
        return rng.choice("EAN")
    if key.startswith("VI."):
        return str(rng.randint(1, 5))
    if last == "year":
        return rng.choice(["I", "II", "III", "IV"])
    return word(rng)


def choose_fields(regions, rng):
    """A realistic partial fill: most of I, two family rows, Section IV blocks, scattered V-X entries."""
    keys = []
    for k in regions:
        sec = k.split(".")[0]
        if sec == "I":
            keys.append(k)
        elif sec == "II" and k.split(".")[1] in ("father", "mother") and rng.random() < 0.7:
            keys.append(k)
        elif sec == "III" and ".row1." in k and "panel1" in k:
            keys.append(k)
        elif sec == "IV":
            parts = k.split(".")
            if parts[-1] in ("table", "below_table_right", "teacher_in_charge", "footer_school", "footer_division"):
                continue
            if parts[2].startswith("row") and int(parts[2][3:]) > 8:
                continue
            if parts[-1] in ("teacher", "rating_5", "rating_6"):
                continue
            keys.append(k)
        elif sec in ("V", "VI") and rng.random() < 0.35:
            keys.append(k)
        elif sec in ("VII", "X") and ".row1." in k or (sec in ("VII", "X") and ".row2." in k):
            keys.append(k)
    return keys


# ----------------------------------------------------------------------------- drawing
def fit_font(path, text, box_w, box_h, cap_ratio):
    size = max(8, int(box_h * cap_ratio / 0.7))
    while size > 8:
        f = ImageFont.truetype(str(path), size)
        l, t, r, b = f.getbbox(text)
        if r - l <= box_w * 0.92:
            return f
        size -= 1
    return ImageFont.truetype(str(path), 8)


def draw_fill(ref_gray, regions, keys, rng, style, values):
    page = Image.fromarray(ref_gray).convert("L")
    d = ImageDraw.Draw(page)
    H, W = ref_gray.shape
    # Real 1994-95 pages do not carry the reconstruction label: blank both margin
    # bands so registration cannot use the label text as a feature.
    mm = W / 420.0
    d.rectangle([0, 0, W, int(12 * mm)], fill=255)
    d.rectangle([0, int(289 * mm), W, H], fill=255)
    font_path = TYPED_FONT if style == "typed" else rng.choice(HAND_FONTS)
    truth = {}
    for k in keys:
        x1, y1, x2, y2 = regions[k]["coordinates"]
        bx1, by1, bx2, by2 = x1 * W, y1 * H, x2 * W, y2 * H
        bw, bh = bx2 - bx1, by2 - by1
        text = values[k]
        cap = rng.uniform(0.55, 0.8) if style == "hand" else 0.6
        f = fit_font(font_path, text, bw, bh, cap)
        l, t, r, b = f.getbbox(text)
        tw, th = r - l, b - t
        x = bx1 + rng.uniform(0.03, max(0.04, (bw - tw) / bw - 0.03)) * bw if bw > tw else bx1 + 2
        # baseline wander: handwriting sits low and often rises above the box on short rows
        y = by1 + (bh - th) * rng.uniform(0.2, 0.95 if style == "hand" else 0.6) - t
        if style == "hand" and regions[k].get("short_row") and rng.random() < 0.25:
            y -= bh * rng.uniform(0.15, 0.35)
        layer = Image.new("L", page.size, 0)
        ImageDraw.Draw(layer).text((x, y), text, font=f, fill=255)
        ink = np.array(layer) > 96
        ys, xs = np.nonzero(ink)
        inside = ink[int(by1):int(math.ceil(by2)), int(bx1):int(math.ceil(bx2))].sum()
        truth[k] = {"value": text, "ink_px": int(ink.sum()), "ink_inside_px": int(inside),
                    "ink_box": [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())] if len(xs) else None}
        d.text((x, y), text, font=f, fill=rng.randint(15, 70))
    return np.array(page), truth, font_path.name


def degrade(img, rng):
    """Phone-photo/scan degradations; returns (image, H_ref_to_img)."""
    H, W = img.shape
    out_w, out_h = int(W * 1.08), int(H * 1.08)
    src = np.float32([[0, 0], [W, 0], [W, H], [0, H]])
    j = lambda s: rng.uniform(-s, s)
    ox, oy = (out_w - W) / 2, (out_h - H) / 2
    dst = np.float32([[ox + j(0.02 * W), oy + j(0.02 * H)], [ox + W + j(0.02 * W), oy + j(0.02 * H)],
                      [ox + W + j(0.02 * W), oy + H + j(0.02 * H)], [ox + j(0.02 * W), oy + H + j(0.02 * H)]])
    Hm = cv2.getPerspectiveTransform(src, dst)
    ang = math.radians(rng.uniform(-3, 3))
    c, s = math.cos(ang), math.sin(ang)
    cx, cy = out_w / 2, out_h / 2
    R = np.array([[c, -s, cx - c * cx + s * cy], [s, c, cy - s * cx - c * cy], [0, 0, 1]])
    Hm = R @ Hm
    warped = cv2.warpPerspective(img, Hm, (out_w, out_h), borderValue=int(rng.uniform(120, 200)),
                                 flags=cv2.INTER_LINEAR)
    # paper tone + illumination gradient + blur + noise + JPEG
    grad = np.linspace(rng.uniform(0.75, 0.95), 1.0, out_w)[None, :] * np.linspace(rng.uniform(0.85, 1.0), 1.0, out_h)[:, None]
    g = warped.astype(np.float32) * 0.92 * grad + 8
    g = cv2.GaussianBlur(g, (0, 0), rng.uniform(0.4, 1.1))
    g += np.random.default_rng(rng.randint(0, 2**31)).normal(0, rng.uniform(2, 7), g.shape)
    g = np.clip(g, 0, 255).astype(np.uint8)
    ok, enc = cv2.imencode(".jpg", g, [cv2.IMWRITE_JPEG_QUALITY, int(rng.uniform(60, 85))])
    return cv2.imdecode(enc, cv2.IMREAD_GRAYSCALE), Hm


def load_regions():
    data = json.loads(REGIONS_FILE.read_text(encoding="utf-8"))
    return {k: v for k, v in data.items() if not k.startswith("_")}, data


def generate(out, pages, seed):
    out.mkdir(parents=True, exist_ok=True)
    ref = cv2.imread(str(REF_PNG), cv2.IMREAD_GRAYSCALE)
    regions, _ = load_regions()
    for i in range(pages):
        rng = random.Random(seed * 100 + i)
        style = "typed" if i % 3 == 2 else "hand"
        keys = choose_fields(regions, rng)
        values = {k: value_for(k, regions[k]["data_type"], rng) for k in keys}
        for k in keys:                       # keep school years consistent: 19xx-19(xx+1)
            if k.endswith(".sy_to") and k.replace(".sy_to", ".sy_from") in values:
                values[k] = str(int(values[k.replace(".sy_to", ".sy_from")]) + 1)
        clean, truth, font = draw_fill(ref, regions, keys, rng, style, values)
        noisy, Hm = degrade(clean, rng)
        cv2.imwrite(str(out / f"page_{i:02d}_clean.png"), clean)
        cv2.imwrite(str(out / f"page_{i:02d}.png"), noisy)
        (out / f"page_{i:02d}.json").write_text(json.dumps({
            "synthetic": True, "seed": seed * 100 + i, "style": style, "font": font,
            "H_ref_to_image": Hm.tolist(), "ref_size": [ref.shape[1], ref.shape[0]], "fields": truth},
            indent=1), encoding="utf-8")
        print(f"page_{i:02d}: {style:5s} {font:32s} {len(keys)} fields")


# ----------------------------------------------------------------------------- evaluation
def norm(s):
    return "".join(ch for ch in s.upper() if ch.isalnum())


def cer(a, b):
    a, b = norm(a), norm(b)
    if not a:
        return 0.0 if not b else 1.0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return min(1.0, prev[-1] / len(a))


def ocr(img, region, W, H, pad=0.12):
    import pytesseract
    x1, y1, x2, y2 = region["coordinates"]
    bw, bh = (x2 - x1) * W, (y2 - y1) * H
    a = max(0, int(x1 * W - bw * 0.02)); b = max(0, int(y1 * H - bh * pad))
    c = min(W, int(x2 * W + bw * 0.02)); d = min(H, int(y2 * H + bh * pad))
    crop = img[b:d, a:c]
    if crop.size == 0:
        return ""
    scale = max(1.0, 64.0 / crop.shape[0])
    crop = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    # remove the printed ruling lines that cross short rows
    bw_ = cv2.adaptiveThreshold(crop, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 15)
    hk = cv2.getStructuringElement(cv2.MORPH_RECT, (max(15, crop.shape[1] // 3), 1))
    vk = cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(15, int(crop.shape[0] * 0.8))))
    lines = cv2.morphologyEx(bw_, cv2.MORPH_OPEN, hk) | cv2.morphologyEx(bw_, cv2.MORPH_OPEN, vk)
    clean = 255 - cv2.subtract(bw_, lines)
    clean = cv2.copyMakeBorder(clean, 12, 12, 12, 12, cv2.BORDER_CONSTANT, value=255)
    cfg = f"--psm {region.get('ocr_psm', 7)}"
    if region.get("whitelist"):
        cfg += f" -c tessedit_char_whitelist={region['whitelist']}"
    return pytesseract.image_to_string(clean, config=cfg).strip()


def bucket():
    return {"n": 0, "exact": 0, "cer_sum": 0.0}


def add(b, truth, got):
    b["n"] += 1
    b["exact"] += int(norm(truth) == norm(got))
    b["cer_sum"] += cer(truth, got)


def summarize(b):
    return {"n": b["n"], "exact_match": round(b["exact"] / b["n"], 3) if b["n"] else None,
            "mean_cer": round(b["cer_sum"] / b["n"], 3) if b["n"] else None}


def evaluate(out, report_path):
    from align_to_reference import estimate_alignment
    from geometry import rot90_matrix
    ref = cv2.imread(str(REF_PNG), cv2.IMREAD_GRAYSCALE)
    H_, W_ = ref.shape
    px_per_mm = W_ / 420.0
    regions, _ = load_regions()
    rep = {"pages": [], "alignment": {}, "boundaries": {}, "ocr": {}}
    align_err_all, align_err_short = [], []
    boundary = {"all": [], "short": [], "tall": []}
    ocr_b = {}
    for gt_path in sorted(out.glob("page_??.json")):
        gt = json.loads(gt_path.read_text(encoding="utf-8"))
        img = cv2.imread(str(gt_path.with_suffix(".png")), cv2.IMREAD_GRAYSCALE)
        clean = cv2.imread(str(out / (gt_path.stem + "_clean.png")), cv2.IMREAD_GRAYSCALE)
        est = estimate_alignment(cv2.cvtColor(img, cv2.COLOR_GRAY2BGR), cv2.cvtColor(ref, cv2.COLOR_GRAY2BGR))
        page = {"page": gt_path.stem, "style": gt["style"], "font": gt["font"], "registered": est["ok"],
                "inliers": est["inliers"], "detail": est["detail"]}
        Ht = np.array(gt["H_ref_to_image"])
        aligned = None
        if est["H"] is not None:
            Hest = est["H"] @ rot90_matrix(est["quarter_turns"], img.shape[1], img.shape[0])
            errs = []
            for k, r in regions.items():
                x1, y1, x2, y2 = r["coordinates"]
                c = np.array([(x1 + x2) / 2 * W_, (y1 + y2) / 2 * H_, 1.0])
                p = Ht @ c; p /= p[2]
                q = Hest @ p; q /= q[2]
                e = float(np.hypot(q[0] - c[0], q[1] - c[1]) / px_per_mm)
                errs.append(e)
                (align_err_short if r.get("short_row") else align_err_all).append(e)
            page["region_centre_error_mm"] = {"median": round(float(np.median(errs)), 3),
                                              "p95": round(float(np.percentile(errs, 95)), 3),
                                              "max": round(float(np.max(errs)), 3)}
            if est["ok"]:
                aligned = cv2.warpPerspective(img, Hest, (W_, H_), borderValue=255)
        for k, t in gt["fields"].items():
            frac = t["ink_inside_px"] / t["ink_px"] if t["ink_px"] else 1.0
            boundary["all"].append(frac)
            boundary["short" if regions[k].get("short_row") else "tall"].append(frac)
            sec = k.split(".")[0]
            for cond, im in (("clean", clean), ("registered_degraded", aligned)):
                if im is None:
                    continue
                got = ocr(im, regions[k], W_, H_)
                for name in (f"{cond}|all", f"{cond}|{gt['style']}", f"{cond}|section_{sec}",
                             f"{cond}|{'short' if regions[k].get('short_row') else 'tall'}",
                             f"{cond}|{gt['style']}|{'short' if regions[k].get('short_row') else 'tall'}"):
                    add(ocr_b.setdefault(name, bucket()), t["value"], got)
        rep["pages"].append(page)
        print(json.dumps(page))
    errs = align_err_all + align_err_short
    if errs:
        rep["alignment"] = {"all_regions": {"median_mm": round(float(np.median(errs)), 3),
                                            "p95_mm": round(float(np.percentile(errs, 95)), 3),
                                            "max_mm": round(float(np.max(errs)), 3)},
                            "short_rows": {"median_mm": round(float(np.median(align_err_short)), 3),
                                           "p95_mm": round(float(np.percentile(align_err_short, 95)), 3),
                                           "max_mm": round(float(np.max(align_err_short)), 3)}}
    for k, v in boundary.items():
        a = np.array(v)
        rep["boundaries"][k] = {"fields": int(a.size), "mean_ink_inside": round(float(a.mean()), 3),
                                "fields_fully_inside": int((a >= 0.999).sum()),
                                "fields_under_90pct_inside": int((a < 0.9).sum())}
    rep["ocr"] = {k: summarize(v) for k, v in sorted(ocr_b.items())}
    Path(report_path).write_text(json.dumps(rep, indent=1), encoding="utf-8")
    print(json.dumps({k: rep[k] for k in ("alignment", "boundaries")}, indent=1))
    return rep


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["generate", "evaluate"])
    ap.add_argument("--out", required=True)
    ap.add_argument("--pages", type=int, default=6)
    ap.add_argument("--seed", type=int, default=1994)
    ap.add_argument("--report", default=None)
    a = ap.parse_args()
    out = Path(a.out)
    if a.cmd == "generate":
        generate(out, a.pages, a.seed)
    else:
        evaluate(out, a.report or str(out / "validation_report.json"))


if __name__ == "__main__":
    main()
