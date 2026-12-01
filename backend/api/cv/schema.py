from apiflask import Schema
from apiflask.fields import String, Boolean, List, Dict


class Form137ExtractOut(Schema):
    student_name = String(allow_none=True)
    birth_date = String(allow_none=True)
    place_of_birth = String(allow_none=True)
    school = String(allow_none=True)
    school_year = String(allow_none=True)
    general_average = String(allow_none=True)
    lrn = String(allow_none=True)
    grade_level = String(allow_none=True)
    sex = String(allow_none=True)
    division = String(allow_none=True)
    district = String(allow_none=True)
    subjects = List(Dict(), allow_none=True)

    # Phase 0: whether the page was processed at all (processed /
    # blank_document / unknown_template / ambiguous_template /
    # template_mismatch / unregistered / extraction_failed), and which
    # template was used and why.
    document_status = String(allow_none=True)
    template = Dict(allow_none=True)

    verification_required = List(String(), allow_none=True)
    restored_fields = List(String(), allow_none=True)
    field_metadata = Dict(allow_none=True)
    details = Dict(allow_none=True)

    # H1: server-signed receipt (api/records/receipt.py); required to create
    # a verified-record draft from this extraction.
    extraction_receipt = Dict(allow_none=True)


class Form137ExtractIn(Schema):
    template = String(load_default="auto")

    enable_hwr = Boolean(load_default=True)
    combined = Boolean(load_default=True)
    detail = Boolean(load_default=False)
    auto_restore = Boolean(load_default=True)
    mode = String(load_default="auto")