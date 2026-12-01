"""
Local research tooling (Phase 1A). Never imported by production inference.

    synthetic_forms  - synthetic Form-137-like pages with exact ground truth
    benchmark        - reproducible pipeline benchmark runner
    engine_check     - real initialization + inference checks for OCR engines
    crop_comparison  - side-by-side legacy vs dual-resolution crop artifacts

All tooling defaults to SYNTHETIC data. Real documents may only be processed
with an explicit authorization reference (see benchmark.py --authorized-by).
"""
