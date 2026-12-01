"""
Reproducible pipeline benchmark runner (Phase 1A).

Runs the production extraction pipeline (form137_ocr.process_image) over a
dataset, once per configuration, each configuration in its own subprocess so
that startup and peak memory are measured cleanly. Records, per document:

    dimensions, configuration, engine availability, template selection,
    alignment, extraction coverage (field statuses), recognition results vs
    ground truth (synthetic datasets only), recognition-crop geometry
    (legacy reference-frame crops and, when available, dual-resolution crops),
    a crop-association score, startup RSS, peak RSS, processing time, errors.

Datasets default to SYNTHETIC (research/synthetic_forms.py). A dataset whose
manifest is not marked synthetic is refused unless --authorized-by names the
institutional authorization that permits local processing of those documents.
No extracted value is printed to the console; values are written only to the
run's output files, which live under backend/CV/research_runs/ (git-ignored).

Usage:
    python -m research.synthetic_forms <dataset_dir> --pages 8
    python -m research.benchmark --dataset <dataset_dir> --configs local,render --label baseline
"""

import argparse
import json
import os
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

CV_DIR = Path(__file__).resolve().parents[1]
RUNS_DIR = CV_DIR / "research_runs"

CONFIGS = {
    # name: environment overrides applied in the worker subprocess
    "local": {"RENDER": ""},
    "render": {"RENDER": "1"},
}


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

class PeakSampler:
    def __init__(self, interval=0.005):
        import psutil
        self.proc = psutil.Process()
        self.interval = interval
        self.peak = self.proc.memory_info().rss
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)
        self._t.start()

    def _run(self):
        while not self._stop.is_set():
            self.peak = max(self.peak, self.proc.memory_info().rss)
            time.sleep(self.interval)

    def reset(self):
        self.peak = self.proc.memory_info().rss

    def rss(self):
        return self.proc.memory_info().rss

    def stop(self):
        self._stop.set()


def _norm(s):
    return " ".join(str(s or "").upper().replace(",", ", ").split()).replace(" ,", ",")


def _cer(pred, truth):
    from validators import _levenshtein_distance
    p, t = _norm(pred), _norm(truth)
    if not t:
        return None
    return round(_levenshtein_distance(p, t) / len(t), 4)


def _ncc(a, b):
    """Normalised cross-correlation of two gray images of equal size."""
    import cv2
    import numpy as np
    a = a.astype(np.float32); b = b.astype(np.float32)
    a -= a.mean(); b -= b.mean()
    den = float(np.sqrt((a * a).sum() * (b * b).sum()))
    return round(float((a * b).sum() / den), 4) if den > 0 else 0.0


def association_scores(crop_bgr, clean_ref, box_px):
    """
    How well a pipeline crop matches the intended field (from the clean,
    synthetic reference-frame rendering) vs the field directly below it.
    """
    import cv2
    x1, y1, x2, y2 = box_px
    truth = cv2.cvtColor(clean_ref[y1:y2, x1:x2], cv2.COLOR_BGR2GRAY)
    h = y2 - y1
    below = cv2.cvtColor(clean_ref[y1 + h:y2 + h, x1:x2], cv2.COLOR_BGR2GRAY)
    if crop_bgr is None or crop_bgr.size == 0:
        return None, None
    g = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2GRAY) if crop_bgr.ndim == 3 else crop_bgr
    g = cv2.resize(g, (truth.shape[1], truth.shape[0]), interpolation=cv2.INTER_AREA)
    return _ncc(g, truth), (_ncc(g, below) if below.shape == truth.shape else None)


def legacy_reference_frame_crops(image_path, regions, regions_path, reference_dir):
    """
    The Phase 0 crop path: warp the whole page into the reference frame at the
    reference image's loaded resolution, then crop fixed boxes.
    """
    import form137_ocr as f
    raw = f.load_image_as_cv2(image_path)
    rep = {}
    page = f.prepare_whole_image(raw, regions_path=regions_path, image_path=image_path,
                                 reference_dir=reference_dir, report=rep)
    return {name: f.extract_region(page, reg) for name, reg in regions.items()}, rep, page.shape


# ---------------------------------------------------------------------------
# worker (runs inside one subprocess per configuration)
# ---------------------------------------------------------------------------

def run_worker(dataset: Path, config: str, out_path: Path, enable_hwr: bool, label: str):
    t_start = time.perf_counter()
    sampler = PeakSampler()
    rss_python = sampler.rss()
    sys.path.insert(0, str(CV_DIR))
    import cv2
    import inspect
    import form137_ocr as f
    from export_form137 import to_target_schema
    from research.engine_check import check_all
    rss_after_imports = sampler.rss()
    import_s = time.perf_counter() - t_start

    manifest = json.loads((dataset / "manifest.json").read_text(encoding="utf-8"))
    regions_path = str(dataset / manifest["regions"])
    regions = f.load_regions(regions_path)
    base_w, base_h = manifest.get("base_frame", [2000, 1500])

    engines = check_all()
    supports_debug = "debug_crops" in inspect.signature(f.process_image).parameters

    header = {
        "kind": "worker_header", "label": label, "config": config, "env": CONFIGS[config],
        "enable_hwr": enable_hwr, "dataset": str(dataset), "synthetic": bool(manifest.get("synthetic")),
        "python": sys.version.split()[0], "opencv": cv2.__version__,
        "rss_python_start_mb": round(rss_python / 1e6, 1),
        "rss_after_pipeline_imports_mb": round(rss_after_imports / 1e6, 1),
        "pipeline_import_s": round(import_s, 2), "engines": engines,
        "dual_resolution_available": supports_debug,
    }
    with open(out_path, "w", encoding="utf-8") as out:
        out.write(json.dumps(header) + "\n")
        for pid in manifest["pages"]:
            page_path = str(dataset / "pages" / f"{pid}.jpg")
            truth_path = dataset / "truth" / f"{pid}.json"
            truth = json.loads(truth_path.read_text(encoding="utf-8")) if truth_path.exists() else None
            rec = {"kind": "document", "page_id": pid, "config": config, "label": label}
            try:
                rec["file_bytes"] = os.path.getsize(page_path)
                rec["input_size_hint"] = truth["photo_size"] if truth else None
                sampler.reset()
                debug = {} if supports_debug else None
                kwargs = dict(regions_path=regions_path, enable_hwr=enable_hwr,
                              reference_dir=str(dataset), auto_restore=True)
                if supports_debug:
                    kwargs["debug_crops"] = debug
                t = time.perf_counter()
                res = f.process_image(page_path, {}, **kwargs)
                rec["process_s"] = round(time.perf_counter() - t, 2)
                rec["peak_rss_mb"] = round(sampler.peak / 1e6, 1)
                doc = res["document"]
                rec["document_status"] = doc.get("status")
                rec["template_selection"] = {k: (doc.get("template_selection") or {}).get(k)
                                             for k in ("mode", "status", "template", "reason")}
                al = doc.get("alignment") or {}
                rec["alignment"] = {k: al.get(k) for k in ("attempted", "ok", "inliers", "detail")}
                rec["geometry"] = doc.get("geometry")
                statuses = {}
                fields = {}
                schema = to_target_schema(res)
                for name, fld in res["fields"].items():
                    st = fld.get("extraction_status")
                    statuses[st] = statuses.get(st, 0) + 1
                    tv = (truth or {}).get("values", {}).get(name)
                    evidence = fld.get("value") or (fld.get("raw") if isinstance(fld.get("raw"), str) else "")
                    fields[name] = {
                        "extraction_status": st, "validation_status": fld.get("validation_status"),
                        "needs_review": fld.get("needs_review"), "method": fld.get("method"),
                        "confidence": fld.get("confidence"),
                        "value": fld.get("value"), "raw": fld.get("raw") if isinstance(fld.get("raw"), str) else None,
                        "truth": tv,
                        "exact_match": (_norm(fld.get("value")) == _norm(tv)) if tv and fld.get("value") else False,
                        "cer_evidence": _cer(evidence, tv) if tv else None,
                        "engines": [(e.get("engine"), e.get("status")) for e in fld.get("engines", [])],
                        "crop_meta": fld.get("crop"),
                        "recognition": fld.get("recognition"),
                    }
                rec["recognition_summary"] = doc.get("recognition_summary")
                rec["field_statuses"] = statuses
                rec["fields"] = fields
                published = {k: v for k, v in schema.items() if k in fields and v}
                rec["published_count"] = len(published)
                rec["published_incorrect"] = sorted(
                    k for k, v in published.items()
                    if truth and _norm(v) != _norm(truth["values"].get(k)))
                # Crop geometry + association (not timed)
                clean = cv2.imread(str(dataset / "truth" / f"{pid}_clean.png")) if truth else None
                legacy, legacy_rep, legacy_frame = legacy_reference_frame_crops(
                    page_path, regions, regions_path, str(dataset))
                rec["legacy_frame_shape"] = list(legacy_frame[:2])
                rec["legacy_alignment_ok"] = legacy_rep.get("ok")
                crops = {}
                for name, reg in regions.items():
                    x1, y1, x2, y2 = reg["coordinates"]
                    box = (int(round(x1 * base_w)), int(round(y1 * base_h)),
                           int(round(x2 * base_w)), int(round(y2 * base_h)))
                    lc = legacy.get(name)
                    entry = {"legacy_hw": list(lc.shape[:2]) if lc is not None else None}
                    if clean is not None:
                        entry["legacy_ncc"], entry["legacy_ncc_adjacent"] = association_scores(lc, clean, box)
                    dc = (debug or {}).get(name)
                    if dc is not None:
                        entry["dual_hw"] = list(dc.shape[:2])
                        if clean is not None:
                            entry["dual_ncc"], entry["dual_ncc_adjacent"] = association_scores(dc, clean, box)
                        meta = res["fields"].get(name, {}).get("crop")
                        if truth and meta and meta.get("quad_source"):
                            import numpy as np
                            import geometry as G
                            q_true = G.apply(np.array(truth["H_ref_to_photo"]),
                                             G.box_quad(G.region_box(reg, base_w, base_h)))
                            err = np.hypot(*(np.array(meta["quad_source"]) - q_true).T)
                            entry["dual_corner_error_px_max"] = round(float(err.max()), 2)
                            entry["dual_corner_error_px_mean"] = round(float(err.mean()), 2)
                            entry["dual_coverage"] = meta.get("coverage")
                    crops[name] = entry
                rec["crops"] = crops
            except Exception as e:
                rec["error"] = f"{type(e).__name__}: {e}"
                rec["traceback"] = traceback.format_exc(limit=5)
            out.write(json.dumps(rec, default=str) + "\n")
            out.flush()
    sampler.stop()


# ---------------------------------------------------------------------------
# driver
# ---------------------------------------------------------------------------

def summarize(jsonl_paths, out_md: Path):
    lines = ["# Benchmark summary", ""]
    for p in jsonl_paths:
        rows = [json.loads(l) for l in Path(p).read_text(encoding="utf-8").splitlines() if l.strip()]
        head = rows[0]
        docs = [r for r in rows[1:] if r.get("kind") == "document"]
        lines += [f"## {head['label']} / {head['config']} (enable_hwr={head['enable_hwr']})", "",
                  f"- python {head['python']}, opencv {head['opencv']}; RSS after pipeline imports "
                  f"{head['rss_after_pipeline_imports_mb']} MB [M]; dual-resolution: {head['dual_resolution_available']}",
                  "- engines: " + ", ".join(f"{k}={'available' if v.get('available') else 'unavailable'}"
                                             for k, v in head["engines"].items()), "",
                  "| page | status | align ok / inliers | time s | peak RSS MB | statuses | published (incorrect) | "
                  "legacy crop h×w (general_average) | dual crop h×w | legacy NCC | dual NCC | dual max corner err px (all fields) |",
                  "|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for d in docs:
            if "error" in d:
                lines.append(f"| {d['page_id']} | ERROR {d['error']} ||||||||||| ")
                continue
            ga = d["crops"].get("general_average", {})
            lines.append(
                f"| {d['page_id']} | {d['document_status']} | {d['alignment']['ok']} / {d['alignment']['inliers']} | "
                f"{d['process_s']} | {d['peak_rss_mb']} | {d['field_statuses']} | {d['published_count']} "
                f"({len(d['published_incorrect'])}) | {ga.get('legacy_hw')} | {ga.get('dual_hw')} | "
                f"{ga.get('legacy_ncc')} | {ga.get('dual_ncc')} | "
                f"{max([c.get('dual_corner_error_px_max') or 0 for c in d['crops'].values()] or [0]) if any('dual_corner_error_px_max' in c for c in d['crops'].values()) else None} |")
        lines.append("")
    out_md.write_text("\n".join(lines), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset", required=True)
    ap.add_argument("--configs", default="local,render")
    ap.add_argument("--label", default="run")
    ap.add_argument("--hwr", action="store_true", help="enable handwriting recognition (TrOCR if installed)")
    ap.add_argument("--out", default=None)
    ap.add_argument("--authorized-by", default=None,
                    help="institutional authorization reference; required for non-synthetic datasets")
    ap.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--config", help=argparse.SUPPRESS)
    ap.add_argument("--worker-out", help=argparse.SUPPRESS)
    args = ap.parse_args()
    dataset = Path(args.dataset).resolve()

    if args.worker:
        run_worker(dataset, args.config, Path(args.worker_out), args.hwr, args.label)
        return

    manifest = json.loads((dataset / "manifest.json").read_text(encoding="utf-8"))
    if not manifest.get("synthetic") and not args.authorized_by:
        sys.exit("Refusing: dataset is not marked synthetic and no --authorized-by reference was given.")

    run_dir = Path(args.out) if args.out else RUNS_DIR / f"{time.strftime('%Y%m%d-%H%M%S')}_{args.label}"
    run_dir.mkdir(parents=True, exist_ok=True)
    meta = {"label": args.label, "dataset": str(dataset), "configs": args.configs, "hwr": args.hwr,
            "authorized_by": args.authorized_by, "started": time.strftime("%Y-%m-%dT%H:%M:%S")}
    (run_dir / "run.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    outputs = []
    for cfg in args.configs.split(","):
        env = dict(os.environ)
        for k, v in CONFIGS[cfg].items():
            if v == "":
                env.pop(k, None)
            else:
                env[k] = v
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        out_path = run_dir / f"{cfg}.jsonl"
        cmd = [sys.executable, "-m", "research.benchmark", "--worker", "--dataset", str(dataset),
               "--config", cfg, "--worker-out", str(out_path), "--label", args.label] + (["--hwr"] if args.hwr else [])
        t = time.perf_counter()
        proc = subprocess.run(cmd, cwd=str(CV_DIR), env=env, capture_output=True, text=True)
        print(f"[{cfg}] exit {proc.returncode} in {time.perf_counter() - t:.1f}s")
        if proc.returncode != 0:
            (run_dir / f"{cfg}.stderr.txt").write_text(proc.stderr[-20000:], encoding="utf-8")
            print(f"  stderr saved to {run_dir / f'{cfg}.stderr.txt'}")
        outputs.append(out_path)
    summarize([p for p in outputs if p.exists()], run_dir / "summary.md")
    print(f"Run written to {run_dir}")


if __name__ == "__main__":
    main()
