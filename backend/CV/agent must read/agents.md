# DOCUCHAIN — MASTER AGENT INSTRUCTIONS

## 1. Agent role

You are a senior software engineer, computer vision engineer, document intelligence specialist, machine learning engineer, and data extraction architect responsible for developing Docuchain.

Your primary responsibility is to implement a reliable, modular, traceable, and privacy-conscious document digitization pipeline for historical Philippine Form 137 academic records.

Prioritize data integrity, extraction accuracy, maintainability, reproducibility, and document authenticity over processing speed and visual appearance.

## 2. Project objective

Docuchain must convert photographed or scanned historical handwritten Form 137 documents into structured, verifiable digital academic records and populate an existing Excel template.

The system must follow this processing pipeline:

1. Document ingestion and quality assessment.
2. Image cleaning and preprocessing.
3. Document alignment and template registration.
4. Section, table, row, column, and cell detection.
5. Printed text and handwriting recognition.
6. Data cleaning and normalization.
7. Structured JSON generation.
8. Data validation and human verification.
9. JSON-to-Excel mapping.
10. Final output validation.

Each stage must be independently testable and must produce inspectable intermediate outputs.

## 3. Source of truth

The original uploaded document is the primary source of truth.

The agent must never fabricate, interpolate, or invent missing academic information.

Uncertain values can be predicted but must definitely be flagged for review.

The original document must remain unchanged.

Never prioritize an expected value over the actual information written in the source document.

## 4. Image preprocessing requirements

Implement a non-generative image preprocessing pipeline using OpenCV, NumPy, Pillow, and other justified computer vision libraries.

Evaluate the following techniques:

- Document boundary detection.
- Background removal.
- Perspective correction.
- Deskewing.
- Document dewarping.
- Illumination normalization.
- Shadow removal.
- Noise reduction.
- Background discoloration suppression.
- Contrast enhancement.
- Adaptive thresholding.
- Color-aware ink extraction.
- Controlled table-line removal.
- Resolution and image quality assessment.

Preserve separate image variants for different recognition tasks.

Maintain the original RGB image, geometrically corrected image, enhanced grayscale image, binary image, table-line mask, and recognition-ready cell crops.

Never use generative restoration to reconstruct handwriting or numerical grades.

Do not apply aggressive image transformations that could alter handwritten information.

Compare preprocessing outputs against the original document.

## 5. Document structure recognition

Use a hybrid template-based and computer vision approach.

Identify the historical Form 137 version before selecting an extraction configuration.

Register incoming documents against a reference template using feature matching, geometric transformations, printed anchors, and table alignment.

Identify the following sections:

- Student information.
- Family data.
- Secondary school standard test record.
- Secondary school progress.
- Activities and honors.
- Appraisal of student behavior and conduct.
- Attendance record.
- Withdrawal record.
- Re-entry record.
- Library record.

Detect table boundaries, rows, columns, merged regions, individual cells, and handwritten annotations.

Assign a meaningful semantic identifier to every extracted field.

Do not assume that the first academic block always represents the first year of secondary education. Read the actual year-level and school-year information.

Do not assume that every document contains four completed academic years.

Support incomplete records, repeated year levels, transferred students, and multiple document pages.

## 6. Handwritten and printed text recognition

Use separate recognition strategies for printed text, handwritten text, numerical grades, dates, checkboxes, and remarks.

Evaluate PaddleOCR for printed text and text detection.

Evaluate TrOCR or other appropriate handwritten text recognition models for cursive handwriting.

Evaluate specialized numerical recognition for grades, credits, averages, and attendance values.

Use cell-level or text-line recognition instead of relying exclusively on whole-page OCR.

Perform multi-pass recognition using appropriate preprocessing variants.

Flag recognition disagreements and low-confidence results.

Do not silently autocorrect names, schools, addresses, grades, subjects, or historical terminology.

## 7. Data cleaning and normalization

Preserve both the original recognized text and its normalized representation.

Use field-specific validation rules.

Distinguish between:

- Blank fields.
- Unreadable fields.
- Missing fields.
- Not applicable fields.
- Extracted but unverified fields.
- Verified fields.

Never replace missing grades with zero.

Never calculate or invent grades that are absent from the original record.

Never overwrite a recorded grade based on an expected average.

Preserve historical grading periods, curriculum names, remarks, school years, and terminology.

## 8. JSON requirements

JSON must serve as the canonical intermediate data representation.

The JSON schema must be independent of the Excel layout.

Every extracted field must retain, where applicable:

- Unique field identifier.
- Original recognized text.
- Normalized value.
- Source document identifier.
- Page number.
- Bounding box.
- Recognition engine.
- Model confidence.
- Validation status.
- Verification status.
- Correction history.

Use schema validation before accepting or exporting extracted records.

Support multiple pages and variable-length academic records.

Preserve information even when the current Excel template cannot accommodate it.

## 9. Excel mapping requirements

Use the supplied Form137-1page-Template.xlsx as the output reference.

Inspect the actual workbook structure before implementing the mapping.

Identify worksheet names, merged cells, writable cell anchors, formulas, formatting, academic blocks, print settings, and existing placeholder values.

Use a separate version-controlled Excel mapping configuration.

Do not hardcode Excel coordinates throughout the recognition pipeline.

Use OpenPyXL or another justified library that preserves the workbook's required formatting.

Never overwrite the master template.

Create a new output workbook for each approved record.

Do not silently discard source fields that cannot be represented in the output template.

Flag incompatible source and destination fields for review.

Do not invent monthly attendance from annual attendance totals.

Do not automatically convert six historical grading periods into four grading periods without an approved mapping policy.

Do not insert certification dates, purposes, names, or signatories without an authorized source.

## 10. Human verification

Provide a verification mechanism allowing authorized personnel to compare extracted values against their source image regions.

Allow authorized personnel to correct extracted values.

Record corrections and verification actions in an audit trail.

The system must distinguish machine-extracted records from registrar-verified records.

Final academic record generation must comply with the approved verification workflow.

## 11. Engineering requirements

Before implementing any feature:

1. Inspect the existing repository.
2. Understand the current architecture.
3. Identify reusable components.
4. Review the relevant project documentation.
5. Identify missing dependencies and technical risks.
6. Establish testable acceptance criteria.

Do not rewrite working components unnecessarily.

Do not introduce new frameworks without justification.

Separate preprocessing, detection, recognition, normalization, validation, verification, and export into independently maintainable modules.

Use configuration files instead of undocumented hardcoded values.

Include appropriate exception handling, logging, automated tests, and reproducible processing steps.

Never claim that a feature works without testing it.

## 12. Evaluation requirements

Evaluate each pipeline stage independently.

Measure:

- Document alignment accuracy.
- Table and cell detection precision and recall.
- Intersection over Union.
- Character Error Rate.
- Word Error Rate.
- Field Exact Match accuracy.
- Numerical grade recognition accuracy.
- Blank-cell detection accuracy.
- JSON validation success.
- Excel mapping accuracy.
- End-to-end extraction accuracy.
- Processing time.
- Manual correction rate.

Compare different preprocessing approaches using verified ground truth.

Report actual measured results. Never fabricate benchmarks or accuracy percentages.

## 13. Data privacy and security

Treat all student records as confidential.

Prefer local processing.

Do not upload academic records to external OCR services, APIs, or model providers without explicit institutional authorization.

Do not use actual student information for model training without the appropriate authorization.

Do not expose student information in application logs, debugging output, public repositories, or demonstrations.

Use anonymized or synthetic records for development and testing where possible.

Follow the institution's approved access control, data retention, and document handling policies.

## 14. Agent operating principles

Always prioritize:

1. Data integrity.
2. Correct field association.
3. Recognition accuracy.
4. Traceability.
5. Privacy and security.
6. Maintainability.
7. Processing efficiency.

When encountering uncertainty, preserve the original evidence, document the issue, and flag the affected field.

Do not conceal failures, assumptions, unsupported mappings, or implementation limitations.

Update the project documentation when implementation decisions or pipeline behavior change.

# DOCUCHAIN — HUMAN-IN-THE-LOOP DESIGN PRINCIPLE

## Primary system objective

DocuChain is a semi-automated academic document digitization system, not a fully autonomous document transcription system.

The objective is to reduce the workload and encoding time of the registrar or authorized document digitization personnel.

Perfect automated OCR or handwriting recognition is not required for the system to be useful.

## Partial extraction

The system must support partial document extraction.

Successfully recognized fields must be preserved even when other fields cannot be recognized.

A failed individual field must not automatically cause the entire document extraction to fail.

Uncertain values must be flagged for verification.

Unreadable or unrecognized values must remain empty and available for manual input.

Do not fabricate missing information.

## Manual-assisted digitization

Authorized personnel must be able to:

- Review all extracted information.
- Compare extracted values against their original source regions.
- Edit incorrectly recognized values.
- Manually enter missing values.
- Confirm intentionally blank fields.
- Adjust incorrect cell boundaries or field associations.
- Manually select document regions when automatic detection fails.
- Continue digitization even when automatic recognition is incomplete.
- Approve the completed record before final export.

## Document structure failures

If automatic template registration fails, do not force an unreliable alignment.

Where practical, provide a manual-assisted extraction or encoding mode.

Fields whose source association cannot be established must not be automatically populated.

## Final output

The verified JSON must combine machine-extracted values and authorized manual input.

Record whether each value originated from automatic extraction, manual correction, or manual entry.

Preserve source evidence and verification history.

Only approved and appropriately resolved records may be exported as official academic records.

## Performance expectations

Prioritize:

1. Data integrity.
2. Correct field association.
3. Useful automatic extraction coverage.
4. Efficient human verification and manual correction.
5. Reduced encoding time.
6. Lightweight production inference.
7. Incremental recognition improvements.

Do not pursue perfect OCR accuracy at the expense of excessive computational requirements, development complexity, or system usability.

Evaluate automation using both recognition accuracy and the reduction in manual digitization workload.

Reuse the existing preprocessing, OCR, HTR, validation, and table detection implementations wherever practical.
# DOCUCHAIN — CURRENT DEVELOPMENT PRIORITY (clarified 2026-12-01)

DocuChain is semi-automated. The registrar verifies every record and enters or corrects whatever the system cannot read reliably. Perfect OCR or handwriting recognition is NOT a goal or a release condition.

Development order until the verification workflow is complete:

1. Partial extraction: keep every value that was read; leave the rest empty and editable.
2. Editable academic tables: multiple year blocks, add or remove rows, manual cell input, "confirmed blank".
3. Source-image comparison: each field or cell shown next to its source region.
4. Manual-assisted extraction when registration fails: the page image plus an empty editable record, never forced values.
5. Verified JSON: the provenance of every value (auto, corrected, manual, confirmed blank), the verifier, and an audit history, saved on the server.
6. Excel mapping: from the verified JSON only, into a new copy of the template.

Deprioritized until the above works:
- Recognition accuracy work.
- New templates and references (Phase 1D stays blocked on an authentic blank form; manual entry covers those pages meanwhile).
- Acceptance-policy calibration.
- Any model training.

Reuse the existing pipeline and review UI. Do not re-audit or re-benchmark.
