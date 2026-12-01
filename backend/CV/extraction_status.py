"""
Standard extraction / verification status vocabulary (Phase 0).

Every per-field record produced by the pipeline carries BOTH:

    extraction_status    - what the machine was able to do (values below)
    verification_status  - what a human has done; the pipeline only ever
                           writes "unverified". "verified" is reserved for the
                           registrar workflow (Phase 5) and must never be set
                           by extraction code.

These are kept separate from `validation_status` (the validator's verdict on
the text: exact / normalized / corrected / suspicious / ...) and from
`needs_review` (the boolean the UI uses), which remain for compatibility.

Document-level statuses describe the page as a whole; when a document status
is not DOC_PROCESSED, no field value from that page may be treated as an
extracted fact.
"""

# --- Field-level extraction status -----------------------------------------
EXTRACTED = "extracted"                  # engine output that passed validation (still unverified)
BLANK = "blank"                          # the field area contains no ink
UNREADABLE = "unreadable"                # ink present, but no engine produced a usable value
NEEDS_REVIEW = "needs_review"            # a value or suggestion exists but is uncertain
ENGINE_UNAVAILABLE = "engine_unavailable"  # no recognition engine could run for this field
UNKNOWN_TEMPLATE = "unknown_template"    # the page layout was not identified; nothing was read
EXTRACTION_FAILED = "extraction_failed"  # an error stopped extraction for this field
VERIFIED = "verified"                    # human-verified - NEVER assigned by the pipeline

FIELD_STATUSES = (
    EXTRACTED, BLANK, UNREADABLE, NEEDS_REVIEW, ENGINE_UNAVAILABLE,
    UNKNOWN_TEMPLATE, EXTRACTION_FAILED, VERIFIED,
)

UNVERIFIED = "unverified"

# --- Document-level status ---------------------------------------------------
DOC_PROCESSED = "processed"                  # template identified and registered; fields were read
DOC_BLANK = "blank_document"                 # no meaningful content on the page
DOC_UNKNOWN_TEMPLATE = "unknown_template"    # auto-detection found no supported template
DOC_AMBIGUOUS_TEMPLATE = "ambiguous_template"  # two templates matched comparably
DOC_TEMPLATE_MISMATCH = "template_mismatch"  # caller chose a template but the page did not register to it
DOC_UNREGISTERED = "unregistered"            # caller-supplied regions with no reference to register against
DOC_EXTRACTION_FAILED = "extraction_failed"

DOCUMENT_STATUSES = (
    DOC_PROCESSED, DOC_BLANK, DOC_UNKNOWN_TEMPLATE, DOC_AMBIGUOUS_TEMPLATE,
    DOC_TEMPLATE_MISMATCH, DOC_UNREGISTERED, DOC_EXTRACTION_FAILED,
)


def empty_field(extraction_status: str, reason: str, method: str = None) -> dict:
    """
    A field record that carries no value. Used when the pipeline could not
    (or must not) read the field. Confidence is None because no recognition
    result exists - a number here would be fabricated.
    """
    return {
        "value": "",
        "raw": None,
        "confidence": None,
        "validation_status": "empty" if extraction_status == BLANK else extraction_status,
        "needs_review": True,
        "reason": reason,
        "method": method,
        "model": None,
        "suggested_value": None,
        "extraction_status": extraction_status,
        "verification_status": UNVERIFIED,
    }
