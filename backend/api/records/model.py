"""
Verified Form 137 record model (H1) - pure functions, no Flask, no database.

A record keeps three things apart:
    machine_extraction  the server-signed extraction exactly as produced (immutable)
    record              the reviewed values; every leaf is a FieldValue
    audit               append-only events (see service.py)

FieldValue:
    {"value": str|None,
     "origin": automatic | manual_correction | manual_entry | confirmed_blank | unresolved,
     "verified": bool, "verified_by": user id|None, "verified_at": ISO time|None,
     "note": str|None,                       # e.g. why a field is confirmed blank
     "machine": {...}|None}                  # evidence from the extraction for THIS field

Paths address leaves by stable ids, never list positions:
    student.surname | general_average
    academic_blocks.<block_id>.school_year
    academic_blocks.<block_id>.rows.<row_id>.subject
    academic_blocks.<block_id>.rows.<row_id>.periods.<n>      (n = 1..period_count)
    academic_blocks.<block_id>.rows.<row_id>.final_rating

Hierarchy (pre-H4 correction):
    record.source_documents[] -> pages[]          (documents/pages as supplied; none invented)
    record.academic_blocks[]  -> placements[]     (document/page/panel the block was read from;
                                                   [] = not associated; panel_label only if known)
    block.rows[] (subject entries) -> cells (FieldValues) + ocr_readings[]
    One page may hold several blocks (panels); a block may list more than one
    placement only when the form itself spans regions.

Academic structure (H3 + academic-structure update):
    block = one academic year OR one summer / remedial session, in source
            order. It keeps its own school, school year (or session date),
            curriculum year (`grade_level`), `session_type` and rows. A summer
            retake is a SEPARATE block: the original failing entry is never
            overwritten or merged.
    row   = one subject entry exactly as written (original wording and order;
            no fixed subject list). Required presentation fields per entry:
            Curriculum Year (row.curriculum_year - per subject entry, never
            derived), Subject, CS AVE. (cs_ave), Action Taken (action_taken),
            Credits Earned (credits_earned). block.grade_level is the block's
            "Classified as" year level.
            Other source columns are kept: grading periods, final_rating,
            units, remarks.
    Nothing is calculated: CS AVE., Action Taken and Credits Earned are
    captured from the source or entered by a person.

Older records (before session_type / cs_ave / action_taken / credits_earned)
are upgraded on read for DRAFTS only (missing leaves added as unresolved;
see upgrade()). Approved and rejected records are never modified.
"""

import copy
import re
import uuid

SCHEMA_ID = "docuchain.form137.record/1"

ORIGINS = ("automatic", "manual_correction", "manual_entry", "confirmed_blank", "unresolved")

STUDENT_FIELDS = ("surname", "given_name", "middle_name", "lrn", "date_of_birth",
                  "place_of_birth", "sex")
SCHOOL_FIELDS = ("name", "school_id", "division", "district")
# grade_level = the block's "Classified as" year level (path name kept for
# stored records). Curriculum Year is a separate field on every row.
BLOCK_FIELDS = ("grade_level", "school_year", "school", "session_type", "general_average")
ROW_FIELDS = ("curriculum_year", "subject", "cs_ave", "action_taken", "credits_earned",
              "final_rating", "units", "remarks")
REQUIRED_ENTRY_FIELDS = ("curriculum_year", "subject", "cs_ave", "action_taken", "credits_earned")

# Why a field has no transcribed value (confirm_blank reason). Distinct states:
#   blank               the cell is empty on the paper
#   unreadable          there is writing, but no one can read it
#   not_on_form         this form has no such field/column
#   source_unavailable  the supplied source does not show it (damaged, cut off, page missing)
BLANK_REASONS = ("blank", "unreadable", "not_on_form", "source_unavailable")

# Template column semantics (template.schema.json) -> row field. Only used
# when the template DECLARES the semantic; never guessed.
COLUMN_SEMANTIC_FIELDS = {"final_rating": "final_rating", "cs_ave": "cs_ave", "credits": "credits_earned",
                          "units": "units", "action_taken": "action_taken", "remarks": "remarks",
                          "curriculum_year": "curriculum_year"}
MAX_PLACEMENTS = 4
MAX_LABEL_LEN = 120
ALLOWED_PERIOD_COUNTS = (0, 2, 3, 4, 6)   # 0: the source has no grading-period columns
SESSION_TYPES = ("regular", "summer", "remedial", "other")
_SESSION_RE = re.compile(r"^(regular|summer|remedial)$|^other: \S.*$")

# Approval policy (agents.md, human verification). Name fields cannot be
# confirmed blank; every other field may be confirmed blank WITH a note.
NON_BLANK_FIELDS = ("student.surname", "student.given_name")
MANDATORY_FIELDS = ("student.surname", "student.given_name")
MANDATORY_BLOCK_FIELDS = ("school_year",)
MANDATORY_ROW_FIELDS = ("subject",)
MIN_ACADEMIC_BLOCKS = 1

# Extraction keys -> record paths (ReviewPage data contract)
SIMPLE_MAP = {
    "lrn": "student.lrn",
    "birth_date": "student.date_of_birth",
    "place_of_birth": "student.place_of_birth",
    "sex": "student.sex",
    "school": "school.name",
    "division": "school.division",
    "district": "school.district",
    "general_average": "general_average",
}
BLOCK0_MAP = {"school_year": "school_year", "grade_level": "grade_level"}


class ChangeError(ValueError):
    """A change cannot be applied; message is safe to return (no values echoed)."""


# --- construction -------------------------------------------------------------

def _new_id(prefix):
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


def field(value=None, origin="unresolved", machine=None, verified=False):
    return {"value": value, "origin": origin, "verified": verified, "verified_by": None,
            "verified_at": None, "note": None, "blank_reason": None, "machine": machine}


def _machine_evidence(meta: dict, published):
    if not meta and published in (None, ""):
        return None
    meta = meta or {}
    return {
        "published_value": published if published not in ("",) else None,
        "provisional_value": meta.get("provisional_value"),
        "suggested_value": meta.get("suggested_value"),
        "raw": meta.get("raw") if not isinstance(meta.get("raw"), (dict, list)) else None,
        "confidence": meta.get("confidence"),
        "confidence_source": meta.get("confidence_source"),
        "validation_status": meta.get("validation_status"),
        "extraction_status": meta.get("extraction_status"),
        "needs_review": meta.get("needs_review"),
        "method": meta.get("method"),
        "reason": meta.get("reason"),
        "source_region": meta.get("source_region") or meta.get("crop"),
    }


def _from_machine(published, meta):
    """
    A value the server PUBLISHED (passed validation) starts as automatic and
    unverified. A flagged value is NOT copied into the record: it stays
    unresolved, with the provisional reading kept as machine evidence.
    """
    ev = _machine_evidence(meta, published)
    if published not in (None, ""):
        return field(str(published), "automatic", ev)
    return field(None, "unresolved", ev)


def new_block(period_count=4, block_id=None):
    if period_count not in ALLOWED_PERIOD_COUNTS:
        raise ChangeError(f"period_count must be one of {ALLOWED_PERIOD_COUNTS}")
    # placements: [{document_id, page_id, panel_label}] - where on the source the
    # block was read; [] = not (yet) associated
    blk = {"block_id": block_id or _new_id("blk"), "period_count": period_count, "rows": [],
           "placements": []}
    for f in BLOCK_FIELDS:
        blk[f] = field()
    return blk


def new_row(period_count, row_id=None):
    row = {"row_id": row_id or _new_id("row"),
           "periods": {str(i): field() for i in range(1, period_count + 1)},
           # immutable machine readings not (yet) tied to a known column
           "ocr_readings": []}
    for f in ROW_FIELDS:
        row[f] = field()
    return row


def empty_record():
    return {
        "student": {f: field() for f in STUDENT_FIELDS},
        "school": {f: field() for f in SCHOOL_FIELDS},
        "general_average": field(),
        "academic_blocks": [],
        "source_documents": [],
    }


def _split_name(full):
    if not full:
        return None, None
    if "," in full:
        sur, given = full.split(",", 1)
        return sur.strip() or None, given.strip() or None
    return None, None


def new_document(label=None, document_sha256=None, origin="manual"):
    return {"document_id": _new_id("doc"), "label": label, "document_sha256": document_sha256,
            "origin": origin, "pages": []}


def new_page(page_number=None, label=None, registered=None, template=None):
    return {"page_id": _new_id("pg"), "page_number": page_number, "label": label,
            "registered": registered, "template": template}


def record_from_extraction(extraction: dict, period_count=4, source_sha256=None):
    """
    Build the reviewable record from the extraction response (to_target_schema
    output, as consumed by ReviewPage). With no extraction - or a page that
    could not be read - every field is unresolved and the record is filled
    manually.
    """
    rec = empty_record()
    if not extraction:
        rec["academic_blocks"].append(new_block(period_count))
        return rec
    meta = extraction.get("field_metadata") or {}

    # name: split "SURNAME, GIVEN" only when the separator is present; each
    # part keeps its own machine evidence (published or provisional part).
    name_meta = meta.get("student_name") or {}
    published = extraction.get("student_name")
    candidate = published or name_meta.get("provisional_value")
    sur, given = _split_name(candidate if isinstance(candidate, str) else None)
    for leaf, part in (("surname", sur), ("given_name", given)):
        ev = _machine_evidence(name_meta, published)
        if ev is not None:
            ev["published_value"] = part if published else None
            ev["provisional_value"] = part
            ev["unsplit_value"] = candidate if not (sur or given) else None
        rec["student"][leaf] = (field(part, "automatic", ev) if (published and part)
                                else field(None, "unresolved", ev))

    for key, path in SIMPLE_MAP.items():
        section, _, leaf = path.rpartition(".")
        if key == "birth_date":
            value = extraction.get("birth_date") or extraction.get("date_of_birth")
            m = meta.get("birth_date") or meta.get("date_of_birth")
        else:
            value, m = extraction.get(key), meta.get(key)
        fv = _from_machine(value, m)
        if section:
            rec[section][leaf] = fv
        else:
            rec[leaf] = fv

    blk = new_block(period_count)
    for key, leaf in BLOCK0_MAP.items():
        blk[leaf] = _from_machine(extraction.get(key), meta.get(key))

    # the uploaded document and its page (page number only if the extraction states it)
    tpl = extraction.get("template") or {}
    doc = new_document(document_sha256=source_sha256, origin="extraction")
    page = new_page(page_number=extraction.get("page") if isinstance(extraction.get("page"), int) else None,
                    registered=extraction.get("document_status") == "processed",
                    template=tpl.get("template") if isinstance(tpl, dict) else None)
    doc["pages"].append(page)
    rec["source_documents"].append(doc)
    # panel_label stays None: the extraction does not identify which panel it read
    blk["placements"] = [{"document_id": doc["document_id"], "page_id": page["page_id"], "panel_label": None}]

    sub_meta = meta.get("subjects") or {}
    columns = sub_meta.get("columns") if isinstance(sub_meta.get("columns"), dict) else {}
    published_rows = extraction.get("subjects") or []
    rows = published_rows or (sub_meta.get("provisional_value") or [])
    rows_published = bool(published_rows)
    for row_index, r in enumerate(rows if isinstance(rows, list) else []):
        row = new_row(period_count)
        ev = (r.get("evidence") or {}) if isinstance(r, dict) else {}
        for key in ("name", "grade"):
            val = r.get(key) if isinstance(r, dict) else None
            cell_ev = ev.get("subject" if key == "name" else "grade") or {}
            col = columns.get("subject" if key == "name" else "grade") or {}
            source_column = {"extracted_as": key, "index": col.get("index"), "label": col.get("label"),
                             "semantic": col.get("semantic"), "row_index": row_index}
            m = {"published_value": val if rows_published else None,
                 "provisional_value": val, "needs_review": r.get("needs_review", not rows_published),
                 "method": cell_ev.get("method") or sub_meta.get("method"),
                 "confidence": cell_ev.get("confidence"),
                 "validation_status": cell_ev.get("validation_status"),
                 "raw": cell_ev.get("raw") if not isinstance(cell_ev.get("raw"), (dict, list)) else None,
                 "source_region": cell_ev.get("source_region"),
                 "source_column": source_column}
            if key == "name":
                if isinstance(r, dict) and r.get("subject_suggestion"):
                    m["suggested_value"] = r.get("subject_suggestion")
                leaf = "subject"
            else:
                leaf = COLUMN_SEMANTIC_FIELDS.get(col.get("semantic"))
                if leaf is None:
                    # F2: the printed column is unknown - keep the reading
                    # visible but unassigned; a person decides where it goes.
                    if val not in (None, "") or cell_ev:
                        reading = dict(m, reading_id=_new_id("rd"), value=None if val in (None, "") else str(val))
                        row["ocr_readings"].append(reading)
                    continue
            row[leaf] = (field(str(val), "automatic", m) if (rows_published and val not in (None, ""))
                         else field(None, "unresolved", m))
        blk["rows"].append(row)
    rec["academic_blocks"].append(blk)
    return rec


# --- addressing ------------------------------------------------------------------

def _find(seq, key, ident):
    for i, item in enumerate(seq):
        if item.get(key) == ident:
            return i, item
    raise ChangeError(f"unknown {key}")


def get_leaf(rec, path):
    parts = path.split(".")
    if parts[0] in ("student", "school") and len(parts) == 2:
        sec = rec[parts[0]]
        if parts[1] not in sec:
            raise ChangeError("unknown field path")
        return sec[parts[1]]
    if parts == ["general_average"]:
        return rec["general_average"]
    if parts[0] == "academic_blocks" and len(parts) >= 3:
        _, blk = _find(rec["academic_blocks"], "block_id", parts[1])
        if len(parts) == 3 and parts[2] in BLOCK_FIELDS and parts[2] in blk:
            return blk[parts[2]]
        if len(parts) >= 5 and parts[2] == "rows":
            _, row = _find(blk["rows"], "row_id", parts[3])
            if len(parts) == 5 and parts[4] in ROW_FIELDS and parts[4] in row:
                return row[parts[4]]
            if len(parts) == 6 and parts[4] == "periods" and parts[5] in row["periods"]:
                return row["periods"][parts[5]]
    raise ChangeError("unknown field path")


def iter_leaves(rec):
    for sec in ("student", "school"):
        for k, v in rec[sec].items():
            yield f"{sec}.{k}", v
    yield "general_average", rec["general_average"]
    for blk in rec["academic_blocks"]:
        b = f"academic_blocks.{blk['block_id']}"
        for f in BLOCK_FIELDS:
            if f in blk:
                yield f"{b}.{f}", blk[f]
        for row in blk["rows"]:
            r = f"{b}.rows.{row['row_id']}"
            for f in ROW_FIELDS:
                if f in row:
                    yield f"{r}.{f}", row[f]
            for n, v in row["periods"].items():
                yield f"{r}.periods.{n}", v


# --- changes -----------------------------------------------------------------------

CHANGE_KEYS = {
    "set": {"action", "path", "value"},
    "verify": {"action", "path"},
    "confirm_blank": {"action", "path", "note", "reason"},
    "assign_reading": {"action", "path", "reading_id"},
    "unresolve": {"action", "path"},
    "add_block": {"action", "period_count", "session_type"},
    "remove_block": {"action", "block_id"},
    "add_row": {"action", "block_id"},
    "remove_row": {"action", "block_id", "row_id"},
    "set_period_count": {"action", "block_id", "period_count"},
    "add_document": {"action", "label"},
    "add_page": {"action", "document_id", "page_number", "label"},
    "set_block_placement": {"action", "block_id", "placements"},
}
MAX_VALUE_LEN = 500
MAX_NOTE_LEN = 500


def _machine_value(fv):
    m = fv.get("machine") or {}
    for k in ("published_value", "provisional_value"):
        v = m.get(k)
        if v not in (None, "") and not isinstance(v, (list, dict)):
            return str(v)
    return None


def _snapshot(fv):
    return {k: fv.get(k) for k in ("value", "origin", "verified", "blank_reason")}


def _has_ink_evidence(fv):
    """OCR saw writing here (a reading, or an 'unreadable' / needs-review status)."""
    m = fv.get("machine") or {}
    if any(m.get(k) not in (None, "") and not isinstance(m.get(k), (dict, list))
           for k in ("provisional_value", "published_value", "suggested_value", "raw")):
        return True
    return m.get("extraction_status") in ("unreadable", "needs_review", "extracted")


def _row_of(rec, path):
    parts = path.split(".")
    if len(parts) < 5 or parts[0] != "academic_blocks" or parts[2] != "rows":
        raise ChangeError("path is not a subject-entry cell")
    _, blk = _find(rec["academic_blocks"], "block_id", parts[1])
    _, row = _find(blk["rows"], "row_id", parts[3])
    return row


def _label(v):
    if v is None:
        return None
    if not isinstance(v, str) or len(v.strip()) > MAX_LABEL_LEN:
        raise ChangeError(f"label must be text up to {MAX_LABEL_LEN} characters")
    return v.strip() or None


def apply_change(rec, change, actor_id, now_iso):
    """
    Apply one change in place. Returns an audit event (without actor/time
    envelope fields, which the service adds). The verifier is always the
    authenticated actor; clients cannot name one.
    """
    if not isinstance(change, dict) or change.get("action") not in CHANGE_KEYS:
        raise ChangeError("unknown action")
    action = change["action"]
    extra = set(change) - CHANGE_KEYS[action]
    if extra:
        raise ChangeError(f"unexpected keys for {action}: {sorted(extra)}")

    if action in ("set", "verify", "confirm_blank", "unresolve"):
        path = change.get("path")
        if not isinstance(path, str):
            raise ChangeError("path is required")
        fv = get_leaf(rec, path)
        before = _snapshot(fv)
        if action == "set":
            val = change.get("value")
            if val is None or not isinstance(val, (str, int, float)) or str(val).strip() == "":
                raise ChangeError("set requires a non-empty value; use confirm_blank or unresolve")
            val = str(val).strip()
            if len(val) > MAX_VALUE_LEN:
                raise ChangeError("value too long")
            if path.endswith(".session_type"):
                val = normalize_session_type(val)
            mv = _machine_value(fv)
            if mv is not None and val == mv:
                origin = "automatic"           # human confirmed the machine reading
                event = "field_confirmed"
            elif mv is not None:
                origin, event = "manual_correction", "field_corrected"
            else:
                origin, event = "manual_entry", "field_entered"
            fv.update({"value": val, "origin": origin, "note": None, "blank_reason": None})
        elif action == "verify":
            if fv["origin"] == "confirmed_blank":
                raise ChangeError("field is confirmed blank; use set or unresolve")
            if fv["value"] in (None, ""):
                mv = _machine_value(fv)
                if mv is None:
                    raise ChangeError("nothing to verify; use set or confirm_blank")
                fv.update({"value": mv, "origin": "automatic"})
            elif fv["origin"] == "unresolved":
                raise ChangeError("nothing to verify; use set or confirm_blank")
            event = "field_confirmed"
        elif action == "confirm_blank":
            note = change.get("note")
            if path in NON_BLANK_FIELDS:
                raise ChangeError("this field cannot be confirmed blank")
            if not isinstance(note, str) or not note.strip() or len(note) > MAX_NOTE_LEN:
                raise ChangeError("confirm_blank requires a note explaining why the source is blank")
            reason = change.get("reason", "blank")
            if reason not in BLANK_REASONS:
                raise ChangeError(f"reason must be one of {BLANK_REASONS}")
            if reason == "not_on_form" and _has_ink_evidence(fv):
                # writing was detected here, so the column/field exists on this form
                raise ChangeError("OCR found writing in this cell; document it as unreadable or "
                                  "transcribe it instead of 'not on this form'")
            fv.update({"value": None, "origin": "confirmed_blank", "note": note.strip(), "blank_reason": reason})
            event = "field_confirmed_blank"
        else:  # unresolve
            fv.update({"value": None, "origin": "unresolved", "note": None, "blank_reason": None,
                       "verified": False, "verified_by": None, "verified_at": None})
            return {"type": "field_unresolved", "path": path, "before": before, "after": _snapshot(fv)}
        fv.update({"verified": True, "verified_by": actor_id, "verified_at": now_iso})
        return {"type": event, "path": path, "before": before, "after": _snapshot(fv)}

    if action == "assign_reading":
        # A person places an unassigned OCR reading into a cell of the SAME row.
        # The reading itself is never changed; the cell records where it came from.
        path = change.get("path")
        if not isinstance(path, str):
            raise ChangeError("path is required")
        row = _row_of(rec, path)
        fv = get_leaf(rec, path)
        reading = next((x for x in row.get("ocr_readings", []) if x.get("reading_id") == change.get("reading_id")), None)
        if reading is None:
            raise ChangeError("unknown reading_id for this subject entry")
        if reading.get("value") in (None, ""):
            raise ChangeError("this OCR reading has no value; enter the cell manually")
        before = _snapshot(fv)
        machine = {k: v for k, v in reading.items() if k != "reading_id"}
        machine["assigned_from_reading"] = reading["reading_id"]
        fv.update({"value": reading["value"], "origin": "automatic", "note": None, "blank_reason": None,
                   "machine": machine, "verified": True, "verified_by": actor_id, "verified_at": now_iso})
        return {"type": "ocr_reading_assigned", "path": path, "reading_id": reading["reading_id"],
                "before": before, "after": _snapshot(fv)}
    if action == "add_document":
        doc = new_document(label=_label(change.get("label")))
        rec.setdefault("source_documents", []).append(doc)
        return {"type": "document_added", "path": f"source_documents.{doc['document_id']}",
                "after": {"label": doc["label"]}}
    if action == "add_page":
        _, doc = _find(rec.setdefault("source_documents", []), "document_id", change.get("document_id"))
        pn = change.get("page_number")
        if pn is not None and (not isinstance(pn, int) or isinstance(pn, bool) or pn < 1 or pn > 50):
            raise ChangeError("page_number must be 1-50 or omitted")
        if pn is not None and any(p.get("page_number") == pn for p in doc["pages"]):
            raise ChangeError("this document already has that page number")
        pg = new_page(page_number=pn, label=_label(change.get("label")))
        doc["pages"].append(pg)
        return {"type": "page_added", "path": f"source_documents.{doc['document_id']}.pages.{pg['page_id']}",
                "after": {"page_number": pn, "label": pg["label"]}}
    if action == "set_block_placement":
        _, blk = _find(rec["academic_blocks"], "block_id", change.get("block_id"))
        pls = change.get("placements")
        if not isinstance(pls, list) or len(pls) > MAX_PLACEMENTS:
            raise ChangeError(f"placements must be a list of at most {MAX_PLACEMENTS}")
        out = []
        for p in pls:
            if not isinstance(p, dict) or set(p) - {"document_id", "page_id", "panel_label"}:
                raise ChangeError("placement keys: document_id, page_id, panel_label")
            _, doc = _find(rec.get("source_documents", []), "document_id", p.get("document_id"))
            _find(doc["pages"], "page_id", p.get("page_id"))
            item = {"document_id": p["document_id"], "page_id": p["page_id"],
                    "panel_label": _label(p.get("panel_label"))}
            if item in out:
                raise ChangeError("duplicate placement")
            out.append(item)
        before = copy.deepcopy(blk.get("placements", []))
        blk["placements"] = out
        return {"type": "block_placement_changed", "path": f"academic_blocks.{blk['block_id']}",
                "before": before, "after": out}
    if action == "add_block":
        pc = change.get("period_count", 4)
        blk = new_block(pc if isinstance(pc, int) and not isinstance(pc, bool) else -1)
        st = change.get("session_type")
        if st is not None:
            blk["session_type"].update({"value": normalize_session_type(st), "origin": "manual_entry",
                                        "verified": True, "verified_by": actor_id, "verified_at": now_iso})
        rec["academic_blocks"].append(blk)
        return {"type": "block_added", "path": f"academic_blocks.{blk['block_id']}",
                "after": {"period_count": blk["period_count"], "session_type": blk["session_type"]["value"]}}
    if action == "remove_block":
        i, blk = _find(rec["academic_blocks"], "block_id", change.get("block_id"))
        rec["academic_blocks"].pop(i)
        return {"type": "block_removed", "path": f"academic_blocks.{blk['block_id']}",
                "before": copy.deepcopy(blk)}
    if action == "set_period_count":
        # H3: grading-period count of an existing block (e.g. 4 quarters ->
        # 2 semesters). Never silently discards data: periods that would be
        # dropped must be untouched (unresolved, no value, no note).
        pc = change.get("period_count")
        if pc not in ALLOWED_PERIOD_COUNTS or not isinstance(pc, int):
            raise ChangeError(f"period_count must be one of {ALLOWED_PERIOD_COUNTS}")
        _, blk = _find(rec["academic_blocks"], "block_id", change.get("block_id"))
        old = blk["period_count"]
        if pc == old:
            raise ChangeError("period_count is unchanged")
        if pc < old:
            for row in blk["rows"]:
                for n in range(pc + 1, old + 1):
                    fv = row["periods"].get(str(n)) or {}
                    if (fv.get("origin") != "unresolved" or fv.get("value") not in (None, "")
                            or fv.get("note") or fv.get("machine")):
                        raise ChangeError(
                            "cannot reduce the period count: a period to be removed holds a value, "
                            "a confirmation or OCR evidence; clear (unresolve) it first")
        before = {"period_count": old,
                  "rows": {row["row_id"]: {n: copy.deepcopy(row["periods"].get(str(n)))
                                           for n in range(pc + 1, old + 1)}
                           for row in blk["rows"]} if pc < old else None}
        for row in blk["rows"]:
            if pc < old:
                for n in range(pc + 1, old + 1):
                    row["periods"].pop(str(n), None)
            else:
                for n in range(old + 1, pc + 1):
                    row["periods"][str(n)] = field()
        blk["period_count"] = pc
        return {"type": "block_period_count_changed", "path": f"academic_blocks.{blk['block_id']}",
                "before": before, "after": {"period_count": pc}}
    if action == "add_row":
        _, blk = _find(rec["academic_blocks"], "block_id", change.get("block_id"))
        row = new_row(blk["period_count"])
        blk["rows"].append(row)
        return {"type": "row_added", "path": f"academic_blocks.{blk['block_id']}.rows.{row['row_id']}"}
    # remove_row
    _, blk = _find(rec["academic_blocks"], "block_id", change.get("block_id"))
    i, row = _find(blk["rows"], "row_id", change.get("row_id"))
    blk["rows"].pop(i)
    return {"type": "row_removed", "path": f"academic_blocks.{blk['block_id']}.rows.{row['row_id']}",
            "before": copy.deepcopy(row)}


def normalize_session_type(value):
    """regular | summer | remedial | "other: <documented type>" (case-insensitive input)."""
    if not isinstance(value, str):
        raise ChangeError("session_type must be text")
    v = value.strip()
    low = v.lower()
    if low in ("regular", "summer", "remedial"):
        v = low
    elif low.startswith("other:"):
        v = "other: " + v[6:].strip()
    if not _SESSION_RE.match(v) or len(v) > 120:
        raise ChangeError("session_type must be regular, summer, remedial or 'other: <type>'")
    return v


# --- backward compatibility ------------------------------------------------------

def upgrade(rec):
    """
    Add leaves introduced after a record was created (session_type, cs_ave,
    action_taken, credits_earned, block source) as UNRESOLVED fields. Never
    changes an existing value. Returns the added paths. Callers apply this to
    drafts only.
    """
    added = []
    docs = rec.setdefault("source_documents", [])
    for blk in rec.get("academic_blocks", []):
        b = f"academic_blocks.{blk['block_id']}"
        if "placements" not in blk:
            # interim shape {document_sha256, page} -> document/page/placement (no panel invented)
            legacy = blk.pop("source", None)
            blk["placements"] = []
            if isinstance(legacy, dict) and legacy.get("document_sha256"):
                doc = next((d for d in docs if d.get("document_sha256") == legacy["document_sha256"]), None)
                if doc is None:
                    doc = new_document(document_sha256=legacy["document_sha256"], origin="extraction")
                    docs.append(doc)
                pn = legacy.get("page") if isinstance(legacy.get("page"), int) else None
                pg = next((p for p in doc["pages"] if p.get("page_number") == pn), None)
                if pg is None:
                    pg = new_page(page_number=pn)
                    doc["pages"].append(pg)
                blk["placements"] = [{"document_id": doc["document_id"], "page_id": pg["page_id"],
                                      "panel_label": None}]
            added.append(f"{b}.placements")
        for f in BLOCK_FIELDS:
            if f not in blk:
                blk[f] = field()
                added.append(f"{b}.{f}")
        for row in blk.get("rows", []):
            row.setdefault("ocr_readings", [])
            for f in ROW_FIELDS:
                if f not in row:
                    # never derived (e.g. curriculum_year is NOT copied from grade_level)
                    row[f] = field()
                    added.append(f"{b}.rows.{row['row_id']}.{f}")
    return added


# --- presentation (future export; no spreadsheet coordinates here) -----------------

def academic_entries(rec):
    """
    One flat entry per subject row, in source order (block order, then row
    order), with the five required fields kept separately plus their block
    context. Values only as recorded - nothing is computed, merged or
    de-duplicated (a summer retake is its own entry).
    """
    def val(fv):
        return None if not fv else fv.get("value")

    def state(fv):
        # "not_captured" = the record never had this field (older approved records)
        if not fv:
            return "not_captured"
        return fv.get("blank_reason") or fv.get("origin")

    out = []
    for bi, blk in enumerate(rec.get("academic_blocks", [])):
        for ri, row in enumerate(blk.get("rows", [])):
            out.append({
                "block_id": blk["block_id"], "row_id": row["row_id"],
                "block_index": bi, "row_index": ri,
                "session_type": val(blk.get("session_type")),
                "school": val(blk.get("school")),
                "school_year": val(blk.get("school_year")),
                "classified_as": val(blk.get("grade_level")),
                "placements": copy.deepcopy(blk.get("placements") or []),
                "curriculum_year": val(row.get("curriculum_year")),
                "subject": val(row.get("subject")),
                "cs_ave": val(row.get("cs_ave")),
                "action_taken": val(row.get("action_taken")),
                "credits_earned": val(row.get("credits_earned")),
                "states": {f: state(row.get(f)) for f in REQUIRED_ENTRY_FIELDS},
            })
    return out


# --- approval ----------------------------------------------------------------------

def approval_problems(rec):
    """Paths (never values) that block approval, with the reason for each."""
    problems = []
    for path, fv in iter_leaves(rec):
        if fv["origin"] == "unresolved":
            problems.append({"path": path, "reason": "unresolved"})
        elif fv["origin"] == "automatic" and not fv.get("verified"):
            problems.append({"path": path, "reason": "machine value not verified"})
        elif fv["origin"] == "confirmed_blank" and path in NON_BLANK_FIELDS:
            problems.append({"path": path, "reason": "cannot be blank"})
    for path in MANDATORY_FIELDS:
        fv = get_leaf(rec, path)
        if fv["value"] in (None, "") and fv["origin"] != "confirmed_blank":
            problems.append({"path": path, "reason": "mandatory field has no value"})
    if len(rec["academic_blocks"]) < MIN_ACADEMIC_BLOCKS:
        problems.append({"path": "academic_blocks", "reason": f"at least {MIN_ACADEMIC_BLOCKS} academic block required"})
    for blk in rec["academic_blocks"]:
        for f in MANDATORY_BLOCK_FIELDS:
            fv = blk[f]
            if fv["value"] in (None, "") and fv["origin"] != "confirmed_blank":
                problems.append({"path": f"academic_blocks.{blk['block_id']}.{f}",
                                 "reason": "mandatory field has no value"})
        for row in blk["rows"]:
            for f in MANDATORY_ROW_FIELDS:
                fv = row[f]
                if fv["value"] in (None, ""):
                    problems.append({"path": f"academic_blocks.{blk['block_id']}.rows.{row['row_id']}.{f}",
                                     "reason": "row without a subject"})
    # de-duplicate, keep order
    seen, out = set(), []
    for p in problems:
        k = (p["path"], p["reason"])
        if k not in seen:
            seen.add(k)
            out.append(p)
    return out


def summarize(rec):
    counts = {o: 0 for o in ORIGINS}
    unverified = 0
    for _, fv in iter_leaves(rec):
        counts[fv["origin"]] += 1
        if fv["origin"] == "automatic" and not fv.get("verified"):
            unverified += 1
    return {"origins": counts, "unverified_automatic": unverified,
            "blocks": len(rec["academic_blocks"]),
            "rows": sum(len(b["rows"]) for b in rec["academic_blocks"])}
