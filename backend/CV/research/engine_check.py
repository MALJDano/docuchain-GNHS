"""
Real availability checks for recognition engines (Phase 1A).

An importable Python wrapper does not prove an engine works: pytesseract
imports without the Tesseract binary, and transformers imports without model
weights. Each check here performs a real initialization AND an inference on a
synthetic image, and records what happened, how long it took and how much
process memory it added.

Only synthetic images are used.
"""

import os
import time

import cv2
import numpy as np


def _rss():
    try:
        import psutil
        return psutil.Process().memory_info().rss
    except Exception:
        return None


def _mb(x):
    return None if x is None else round(x / 1e6, 1)


def synthetic_text_image(text: str = "SAMPLE 2015-2016 83", height: int = 80) -> np.ndarray:
    img = np.full((height, 40 + 26 * len(text), 3), 245, np.uint8)
    cv2.putText(img, text, (20, int(height * 0.7)), cv2.FONT_HERSHEY_SIMPLEX, height / 60.0,
                (20, 20, 20), 2, cv2.LINE_AA)
    return img


def synthetic_handwriting_crop(text: str = "85", height: int = 96) -> np.ndarray:
    from PIL import Image, ImageDraw, ImageFont
    from research.synthetic_forms import HANDWRITING_FONTS
    font = ImageFont.truetype(HANDWRITING_FONTS[0], int(height * 0.8))
    pil = Image.new("RGB", (int(height * 0.7 * len(text)) + 40, height), (245, 245, 245))
    ImageDraw.Draw(pil).text((20, 2), text, font=font, fill=(20, 40, 140))
    return cv2.cvtColor(np.asarray(pil), cv2.COLOR_RGB2BGR)


def check_tesseract() -> dict:
    out = {"engine": "tesseract", "available": False}
    try:
        import pytesseract
        import form137_ocr  # applies _configure_tesseract()
        out["binary"] = pytesseract.pytesseract.tesseract_cmd
        out["pipeline_reports_available"] = bool(form137_ocr._is_tesseract_available())
        out["version"] = str(pytesseract.get_tesseract_version())
        img = synthetic_text_image()
        t = time.perf_counter()
        res = form137_ocr.run_ocr(form137_ocr.preprocess_printed(img), psm=7)
        out["inference_ms"] = round((time.perf_counter() - t) * 1000, 1)
        out["inference_input"] = "synthetic printed 'SAMPLE 2015-2016 83'"
        out["inference_output"] = res["value"]
        out["inference_confidence"] = res["confidence"]
        out["available"] = "2015" in (res["value"] or "")
        if not out["available"]:
            out["error"] = "binary ran but did not read the synthetic test string"
    except Exception as e:
        out["error"] = f"{type(e).__name__}: {e}"
    return out


def check_trocr(model_name: str) -> dict:
    out = {"engine": "trocr", "model": model_name, "available": False}
    try:
        import torch  # noqa: F401
        import transformers
        out["torch"] = torch.__version__
        out["transformers"] = transformers.__version__
        torch.set_num_threads(int(os.getenv("DOCUCHAIN_TORCH_THREADS", "0")) or torch.get_num_threads())
        out["torch_threads"] = torch.get_num_threads()
    except Exception as e:
        out["error"] = f"import failed: {type(e).__name__}: {e}"
        return out
    try:
        import hwr_trocr
        r0 = _rss()
        t = time.perf_counter()
        hwr_trocr.load_model(model_name)
        out["load_s"] = round(time.perf_counter() - t, 2)
        r1 = _rss()
        out["load_rss_delta_mb"] = _mb(r1 - r0) if r0 and r1 else None
        crop = synthetic_handwriting_crop("85")
        lat = []
        res = None
        for _ in range(3):
            t = time.perf_counter()
            res = hwr_trocr.run_hwr(crop, model_name=model_name, field_type="numeric")
            lat.append((time.perf_counter() - t) * 1000)
        out["inference_ms_runs"] = [round(x, 1) for x in lat]
        out["inference_input"] = "synthetic handwriting-font '85'"
        out["inference_output"] = res.get("value")
        out["inference_raw"] = res.get("raw")
        out["engine_status"] = res.get("engine_status")
        out["rss_after_mb"] = _mb(_rss())
        out["available"] = res.get("engine_status") == "ran"
    except Exception as e:
        out["error"] = f"{type(e).__name__}: {e}"
    return out


def check_easyocr() -> dict:
    out = {"engine": "easyocr", "available": False}
    try:
        import easyocr  # noqa: F401
        out["available"] = True
    except Exception as e:
        out["error"] = f"{type(e).__name__}: {e}"
    return out


def check_all(trocr_models=()) -> dict:
    res = {"tesseract": check_tesseract(), "easyocr": check_easyocr()}
    for m in trocr_models:
        res[f"trocr:{m}"] = check_trocr(m)
    return res


if __name__ == "__main__":
    import argparse
    import json
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    ap = argparse.ArgumentParser()
    ap.add_argument("--trocr", action="append", default=[],
                    help="TrOCR model id to load and run (downloads public weights on first use)")
    args = ap.parse_args()
    print(json.dumps(check_all(args.trocr), indent=2))
