"""
Concurrency / thread-limit probe (Phase 1C). SYNTHETIC datasets only.

Runs N simultaneous process_image() calls in ONE process (as gunicorn threads
would) and reports wall time and peak RSS. Recognition engines are mocked so
the probe isolates image decoding, registration and cropping; run with
--real-ocr to include Tesseract.

    python -m research.concurrency_probe --dataset DS --concurrency 1,2,4 [--render] [--cv-threads N]
"""

import argparse
import json
import os
import sys
import threading
import time
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--concurrency", default="1,2,4")
    ap.add_argument("--render", action="store_true")
    ap.add_argument("--cv-threads", type=int, default=None)
    ap.add_argument("--real-ocr", action="store_true")
    args = ap.parse_args()
    if args.render:
        os.environ["RENDER"] = "1"
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import cv2
    import psutil
    from unittest.mock import patch
    import form137_ocr as f
    import hwr_trocr
    if args.cv_threads is not None:
        cv2.setNumThreads(args.cv_threads)

    ds = Path(args.dataset)
    manifest = json.loads((ds / "manifest.json").read_text(encoding="utf-8"))
    if not manifest.get("synthetic"):
        sys.exit("synthetic datasets only")
    regions_path = str(ds / manifest["regions"])
    pages = [str(ds / "pages" / f"{p}.jpg") for p in manifest["pages"]]
    proc = psutil.Process()

    patches = []
    if not args.real_ocr:
        empty = {"value": "", "raw": None, "confidence": None, "engine": "trocr",
                 "engine_status": "unavailable", "error": "mocked", "confidence_source": None}
        patches = [patch.object(f, "run_ocr", return_value={"value": "", "confidence": None}),
                   patch.object(f, "_is_tesseract_available", return_value=True),
                   patch.object(f, "get_easyocr_reader", return_value=None),
                   patch.object(hwr_trocr, "run_hwr", return_value=empty)]
    for p in patches:
        p.start()

    # warm-up (reference cache) so every level measures the same steady state
    f.process_image(pages[0], {}, regions_path=regions_path, enable_hwr=False, reference_dir=str(ds),
                    auto_restore=False)
    results = []
    for n in [int(x) for x in args.concurrency.split(",")]:
        peak = [proc.memory_info().rss]
        stop = threading.Event()

        def sample():
            while not stop.is_set():
                peak[0] = max(peak[0], proc.memory_info().rss)
                time.sleep(0.005)
        sampler = threading.Thread(target=sample, daemon=True)
        sampler.start()
        base = proc.memory_info().rss
        work = [pages[i % len(pages)] for i in range(n)]
        threads = [threading.Thread(target=f.process_image, args=(w, {}),
                                    kwargs=dict(regions_path=regions_path, enable_hwr=False,
                                                reference_dir=str(ds), auto_restore=False))
                   for w in work]
        t = time.perf_counter()
        for th in threads:
            th.start()
        for th in threads:
            th.join()
        wall = time.perf_counter() - t
        stop.set()
        sampler.join()
        results.append({"concurrency": n, "wall_s": round(wall, 2), "per_doc_s": round(wall / n, 2),
                        "rss_before_mb": round(base / 1e6, 1), "peak_rss_mb": round(peak[0] / 1e6, 1),
                        "peak_minus_before_mb": round((peak[0] - base) / 1e6, 1)})
    for p in patches:
        p.stop()
    print(json.dumps({"config": "render" if args.render else "local", "cv_threads": args.cv_threads,
                      "real_ocr": args.real_ocr, "cv2_threads_effective": cv2.getNumThreads(),
                      "results": results}, indent=2))


if __name__ == "__main__":
    main()
