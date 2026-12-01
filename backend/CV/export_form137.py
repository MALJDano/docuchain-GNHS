#!/usr/bin/env python3
"""
Form 137 JSON Exporter
========================
Runs the extraction pipeline and emits the project's target JSON schema:

    {
      "student_name": "...",
      "lrn": "...",
      "school": "...",
      "grade_level": "...",
      "school_year": "...",
      "general_average": "...",
      "subjects": [ {"name": "...", "grade": "..."} ]
    }

WHAT IS AND ISN'T POPULATED (be aware before trusting output):
  - student_name, lrn, school_year, general_average
        Extracted, where the template has the field and a region is
        calibrated for it.
  - school, grade_level
        NOT calibrated on any template yet. They appear in the output as
        "" so the schema shape is stable, but nothing fills them until
        regions are defined. Add them to regions_<year>.json and they'll
        populate automatically - no code change needed.
  - subjects
        NOT implemented. Populating it needs grade-table cell detection
        (detect ruling lines -> split cells -> OCR each), which is a
        separate piece of work from single-field ROI extraction. Emitted
        as [] rather than omitted, so downstream consumers can rely on
        the key existing.

Fields the template genuinely lacks (e.g. 2008 has no LRN) are also ""
- an empty string here means "not extracted", not "blank on the form".
Check the companion *_detail.json for per-field status if you need to
tell those cases apart.

Usage:
    python export_form137.py images\\2015 -r regions_2015.json -o json_out
    python export_form137.py images\\2015 -r regions_2015.json -o json_out --enable-hwr
"""

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from form137_ocr import (
    load_regions, find_images, process_image, HEIC_SUPPORTED,
)

# Keys in the target schema that come from a single ROI, mapped to the
# field name used in regions_<year>.json.
SIMPLE_FIELDS = {
    "student_name": "student_name",
    "lrn": "lrn",
    "school": "school",
    "grade_level": "grade_level",
    "school_year": "school_year",
    "general_average": "general_average",
    "birth_date": "date_of_birth",
    "place_of_birth": "place_of_birth",
    "sex": "sex",
    "division": "division",
    "district": "district",
}


def _field_metadata(entry: dict) -> dict:
    raw_val = entry.get("raw")
    val = entry.get("value")
    # provisional_value is EVIDENCE for the reviewer: the normalized value if
    # one exists, otherwise the raw text the engine produced. A validator's
    # suggested correction is never used here - it is in suggested_value.
    provisional = val if (val is not None and str(val).strip() != "") else (
        raw_val if (raw_val is not None and not isinstance(raw_val, dict) and str(raw_val).strip() != "") else None)
    return {
        "provisional_value": provisional,
        "suggested_value": entry.get("suggested_value"),
        "raw": raw_val,
        "confidence": entry.get("confidence"),
        "confidence_source": entry.get("confidence_source"),
        "validation_status": entry.get("validation_status"),
        "extraction_status": entry.get("extraction_status"),
        "verification_status": entry.get("verification_status", "unverified"),
        "needs_review": bool(entry.get("needs_review")),
        "restored": bool(entry.get("restored")),
        "reason": entry.get("reason"),
        "method": entry.get("method"),
    }


def to_target_schema(result: dict) -> dict:
    """
    Reshape the pipeline's per-field output into the target schema.

    Fields that failed validation are emitted as null and listed under
    "verification_required", rather than publishing the model's raw guess.
    For historical records an admitted gap is more useful than a confident
    fabrication - "student_name": null beats "student_name":
    "Attendance 400 000 in.000 Illinois".

    Provisional values, raw OCR candidates, suggestions and confidence scores
    are retained in "field_metadata" for Human-in-the-Loop review. Nothing
    here is marked verified: every field carries verification_status
    "unverified" until a registrar acts on it.

    Phase 0 changes:
      - No value is computed. The general average used to be auto-computed
        from subject grades when the form field was blank; agents.md section 7
        forbids calculating grades that are absent from the record.
      - Subject rows that require review are NOT published in "subjects";
        they remain available as field_metadata.subjects.provisional_value.
      - "document_status" reports whether the page was processed at all
        (blank / unknown_template / template_mismatch / ...).
    """
    fields = result.get("fields", {})
    document = result.get("document", {}) or {}
    out, review, restored = {}, [], []
    field_metadata = {}
    doc_status = document.get("status")

    for schema_key, region_name in SIMPLE_FIELDS.items():
        entry = fields.get(region_name)
        if not entry:
            out[schema_key] = None
            not_read = doc_status not in (None, "processed", "template_mismatch", "unregistered")
            field_metadata[schema_key] = {
                "provisional_value": None,
                "suggested_value": None,
                "raw": None,
                "confidence": None,
                "confidence_source": None,
                "validation_status": "missing_region",
                "extraction_status": doc_status if not_read else "not_present_on_template",
                "verification_status": "unverified",
                "needs_review": False,
                "restored": False,
                "reason": ("document was not processed: " + str(doc_status)) if not_read
                          else "Region not defined for this template",
                "method": None,
            }
            continue

        if entry.get("restored"):
            restored.append(schema_key)

        needs_rev = bool(entry.get("needs_review"))
        if needs_rev:
            out[schema_key] = None
            review.append(schema_key)
        else:
            out[schema_key] = entry.get("value") or None

        field_metadata[schema_key] = _field_metadata(entry)

    subjects_entry = fields.get("subjects")
    if subjects_entry and isinstance(subjects_entry.get("value"), list):
        needs_sub_rev = bool(subjects_entry.get("needs_review"))
        out["subjects"] = [] if needs_sub_rev else subjects_entry["value"]
        if needs_sub_rev:
            review.append("subjects")
        meta = _field_metadata(subjects_entry)
        meta["provisional_value"] = subjects_entry.get("value")
        meta["method"] = subjects_entry.get("method", "table_grid")
        if isinstance(subjects_entry.get("columns"), dict):
            meta["columns"] = subjects_entry["columns"]
        field_metadata["subjects"] = meta
    else:
        out["subjects"] = []
        field_metadata["subjects"] = {
            "provisional_value": [],
            "suggested_value": None,
            "raw": None,
            "confidence": None,
            "confidence_source": None,
            "validation_status": "empty",
            "extraction_status": "not_present_on_template",
            "verification_status": "unverified",
            "needs_review": False,
            "restored": False,
            "reason": None,
            "method": None,
        }

    out["document_status"] = doc_status
    out["template"] = {
        "template": document.get("template_era"),
        "selection": document.get("template_selection"),
    }
    out["verification_required"] = review
    out["restored_fields"] = restored
    out["field_metadata"] = field_metadata
    return out


def main():
    parser = argparse.ArgumentParser(
        description="Export Form 137 extraction results as target-schema JSON."
    )
    parser.add_argument("input_dir", metavar="INPUT",
                         help="Folder of form images, OR a single image file")
    parser.add_argument("-r", "--regions", required=True, help="Regions JSON for this template")
    parser.add_argument("-o", "--output-dir", required=True, help="Where to write JSON files")
    parser.add_argument("--enable-hwr", action="store_true",
                         help="Enable TrOCR for handwritten fields (needs torch/transformers)")
    parser.add_argument("--hwr-model", default=None,
                         help="Force ONE model for every handwritten field. By "
                              "default each field is routed to whichever model "
                              "measured best for it (see hwr_trocr.FIELD_MODELS).")
    parser.add_argument("--field-models",
                         help="JSON file mapping field name -> model, overriding "
                              "the built-in routing table.")
    parser.add_argument("--unified-model",
                         help="Use ONE model for every text field, printed and "
                              "handwritten alike, ignoring each region's 'type' "
                              "key and not using Tesseract. Needs a checkpoint "
                              "trained on both (generate_synthetic.py "
                              "--printed-share). Implies --enable-hwr.")
    parser.add_argument("--psm", type=int, default=6)
    parser.add_argument("--reference-dir", default=None,
                         help="Folder to search for the regions file's _reference_image "
                              "(it may have template subfolders). Needed when processing "
                              "a curated image folder that doesn't itself contain the "
                              "reference photos - without it alignment silently skips.")
    parser.add_argument("--detail", action="store_true",
                         help="Also write <name>_detail.json with per-field confidence "
                              "and status, so you can tell 'not extracted' apart from "
                              "'blank on the form'.")
    parser.add_argument("--combined", action="store_true",
                         help="Also write all_records.json containing every image's "
                              "record in one array.")
    args = parser.parse_args()

    if not os.path.isfile(args.regions):
        print(f"Error: regions file '{args.regions}' not found.")
        sys.exit(1)
    if not HEIC_SUPPORTED:
        print("Note: pillow-heif not installed, .HEIC files will fail to load.\n")

    # Accept either a folder or a single image file, so you can process
    # just the documents you care about instead of every re-shoot in a
    # template folder.
    if os.path.isfile(args.input_dir):
        images = [args.input_dir]
    elif os.path.isdir(args.input_dir):
        images = find_images(args.input_dir)
    else:
        print(f"Error: '{args.input_dir}' is not a valid file or directory.")
        sys.exit(1)

    regions = load_regions(args.regions)
    if not images:
        print(f"No images found in: {args.input_dir}")
        sys.exit(1)

    os.makedirs(args.output_dir, exist_ok=True)

    # Warn once about schema keys this template can't fill, so an empty
    # value in the output isn't mistaken for an extraction failure.
    missing = [k for k, v in SIMPLE_FIELDS.items() if v not in regions]
    if missing:
        print(f"Note: no region defined for {', '.join(missing)} in "
              f"{os.path.basename(args.regions)} - these will be empty.\n")

    field_models = None
    if args.field_models:
        from hwr_trocr import load_field_models
        field_models = load_field_models(args.field_models)

    all_records = []
    for path in images:
        stem = Path(path).stem
        print(f"--- {os.path.basename(path)} ---")
        try:
            result = process_image(
                path, regions, regions_path=args.regions, default_psm=args.psm,
                enable_hwr=args.enable_hwr or bool(args.unified_model),
                hwr_model=args.hwr_model,
                reference_dir=args.reference_dir, field_models=field_models,
                unified_model=args.unified_model,
            )
        except Exception as e:
            print(f"  ERROR: {e}")
            continue

        record = to_target_schema(result)
        all_records.append({"source_image": os.path.basename(path), **record})

        out_path = os.path.join(args.output_dir, f"{stem}.json")
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(record, f, indent=4, ensure_ascii=False)

        filled = [k for k, v in record.items()
                  if v and k not in ("subjects", "verification_required")]
        print(f"  extracted: {', '.join(filled) if filled else '(nothing)'}")
        if record["verification_required"]:
            print(f"  needs review: {', '.join(record['verification_required'])}")
        print(f"  saved -> {out_path}")

        if args.detail:
            detail_path = os.path.join(args.output_dir, f"{stem}_detail.json")
            with open(detail_path, "w", encoding="utf-8") as f:
                json.dump(result, f, indent=4, ensure_ascii=False)

    if args.combined and all_records:
        combined_path = os.path.join(args.output_dir, "all_records.json")
        # Merge with any existing records so running this once per template
        # accumulates into one array, rather than the last run overwriting
        # the others. Keyed on source_image so re-running an image updates
        # its entry instead of duplicating it.
        existing = []
        if os.path.isfile(combined_path):
            try:
                with open(combined_path, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, list):
                    existing = loaded
            except (json.JSONDecodeError, OSError):
                print(f"  (could not read existing {combined_path}, starting fresh)")

        by_source = {r.get("source_image"): r for r in existing if isinstance(r, dict)}
        for rec in all_records:
            by_source[rec["source_image"]] = rec
        merged = sorted(by_source.values(), key=lambda r: r.get("source_image") or "")

        with open(combined_path, "w", encoding="utf-8") as f:
            json.dump(merged, f, indent=4, ensure_ascii=False)
        print(f"\nCombined -> {combined_path} ({len(merged)} record(s) total)")

    print(f"\nDone. {len(all_records)} record(s) written to {args.output_dir}")


if __name__ == "__main__":
    main()
