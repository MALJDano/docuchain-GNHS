"""
Verified Form 137 records (H1): draft -> edits/verifications -> approved | rejected.

Identity and time are always taken from the server (JWT identity, server
clock). Clients cannot name a verifier or supply timestamps; change objects
with such keys are rejected (model.CHANGE_KEYS).

Access (record level):
  - every endpoint requires an active staff user in EXTRACTION_ROLES (authz);
  - ALL_ACCESS_ROLES (default Admin, Registrar) may open any record;
    other staff (e.g. Teacher) only records they created. Records outside a
    user's access are reported as 404, not 403, so their existence is not revealed;
  - approve / reject: APPROVER_ROLES (default Admin, Registrar).
"""

import copy
import os
import uuid
from datetime import datetime, timezone

from apiflask import HTTPError

from api.records import model, receipt, repository


def _roles(env, default):
    return frozenset(r.strip() for r in os.getenv(env, default).split(",") if r.strip())


ALL_ACCESS_ROLES = _roles("DOCUCHAIN_RECORD_ALL_ACCESS_ROLES", "Admin,Registrar")
APPROVER_ROLES = _roles("DOCUCHAIN_APPROVER_ROLES", "Admin,Registrar")
MAX_CHANGES_PER_REQUEST = 200


def _now():
    return datetime.now(timezone.utc)


def _event(kind, actor_id, actor_role, at, **extra):
    ev = {"event_id": uuid.uuid4().hex, "type": kind, "actor_id": str(actor_id),
          "actor_role": actor_role, "at": at.isoformat()}
    ev.update({k: v for k, v in extra.items() if v is not None})
    return ev


def permissions(doc, role):
    """UI hints only; every action is still authorized by the server."""
    draft = (doc or {}).get("status") == "draft"
    return {"can_edit": draft, "can_approve": draft and role in APPROVER_ROLES,
            "can_reject": draft and role in APPROVER_ROLES}


def serialize(doc, include_record=True, role=None):
    if doc is None:
        return None
    out = {}
    for k, v in doc.items():
        if k == "_id":
            out["id"] = str(v)
        elif isinstance(v, datetime):
            out[k] = v.isoformat()
        else:
            out[k] = v
    if include_record and doc.get("record") is not None:
        if doc.get("status") == "draft":
            # drafts show (and must resolve) fields added after they were created
            out["record"] = rec = copy.deepcopy(doc["record"])
            model.upgrade(rec)
        else:
            rec = doc["record"]
        out["summary"] = model.summarize(rec)
        if doc.get("status") == "draft":
            out["approval_check"] = model.approval_problems(rec)
        out["permissions"] = permissions(doc, role)
    return out


def _can_access(doc, user_id, role):
    return role in ALL_ACCESS_ROLES or str(doc.get("created_by")) == str(user_id)


def _load(record_id, user_id, role):
    doc = repository.find_by_id(record_id)
    if not doc or not _can_access(doc, user_id, role):
        raise HTTPError(404, message="Record not found.")
    return doc


def _conflict_or_missing(record_id, expected_version):
    doc = repository.find_by_id(record_id)
    if not doc:
        raise HTTPError(404, message="Record not found.")
    if doc.get("status") != "draft":
        raise HTTPError(409, message=(f"Record is {doc.get('status')} and cannot be modified. "
                                      "Amendments require a new revision."),
                        detail={"status": doc.get("status")})
    raise HTTPError(409, message="Record was changed by someone else. Reload and re-apply your edits.",
                    detail={"current_version": doc.get("version"), "your_version": expected_version})


# --- operations -----------------------------------------------------------------

def create_draft(data, user_id, role):
    """
    Returns (serialized_record, created: bool). Idempotent per user: the same
    client_request_id - or, for an extraction, the same receipt - returns the
    existing draft instead of creating a duplicate (repeated clicks, retries).
    """
    now = _now()
    extraction = data.get("extraction")
    rcpt_sig = ((extraction or {}).get("extraction_receipt") or {}).get("signature")
    idem = data.get("client_request_id") or (f"receipt:{rcpt_sig}" if rcpt_sig else None)
    if idem:
        existing = repository.find_by_idempotency(str(user_id), idem)
        if existing:
            return serialize(existing, role=role), False
    period_count = data.get("period_count")
    period_count = 4 if period_count is None else period_count
    if period_count not in model.ALLOWED_PERIOD_COUNTS:
        raise HTTPError(422, message=f"period_count must be one of {model.ALLOWED_PERIOD_COUNTS}")
    events = []
    if extraction:
        try:
            rcpt = receipt.verify(extraction, user_id)
        except receipt.InvalidReceipt as e:
            raise HTTPError(422, message=f"Machine extraction rejected: {e}.")
        machine = receipt.payload_of(extraction)
        source = {"integrity": "server_signed", "source_sha256": rcpt["source_sha256"],
                  "extraction_issued_at": rcpt["issued_at"],
                  "document_status": machine.get("document_status"),
                  "template": machine.get("template")}
        # the signed source hash identifies the uploaded document; its page and
        # the block's placement are recorded without inventing a panel
        rec = model.record_from_extraction(machine, period_count, source_sha256=rcpt["source_sha256"])
    else:
        machine = None
        source = {"integrity": "none", "source_sha256": None, "extraction_issued_at": None,
                  "document_status": None, "template": None}
        rec = model.record_from_extraction(None, period_count)
    events.append(_event("record_created", user_id, role, now,
                         after={"with_machine_extraction": machine is not None,
                                "document_status": source["document_status"]}))
    doc = {
        "schema": model.SCHEMA_ID,
        "status": "draft",
        "version": 1,
        "request_id": data.get("request_id"),
        "source": source,
        "machine_extraction": machine,
        "record": rec,
        "created_by": str(user_id), "created_by_role": role, "created_at": now,
        "updated_by": str(user_id), "updated_at": now,
        "approval": None, "rejection": None,
        "idempotency_key": idem,
        "audit": events,
    }
    try:
        return serialize(repository.insert(doc), role=role), True
    except repository.DuplicateDraft as dup:
        if dup.existing:
            return serialize(dup.existing, role=role), False
        raise HTTPError(409, message="A draft for this request is being created. Reload the page.")


def get(record_id, user_id, role):
    return serialize(_load(record_id, user_id, role), role=role)


def list_records(user_id, role, status=None, request_id=None):
    q = {}
    if role not in ALL_ACCESS_ROLES:
        q["created_by"] = str(user_id)
    if status:
        q["status"] = status
    if request_id:
        q["request_id"] = request_id
    return [serialize(d, include_record=False) for d in repository.list_summaries(q)]


def get_audit(record_id, user_id, role):
    doc = _load(record_id, user_id, role)
    return {"id": str(doc["_id"]), "version": doc.get("version"), "events": doc.get("audit", [])}


def apply_changes(record_id, data, user_id, role):
    doc = _load(record_id, user_id, role)
    version, changes = data["version"], data["changes"]
    if doc.get("status") != "draft":
        _conflict_or_missing(record_id, version)
    if not changes or len(changes) > MAX_CHANGES_PER_REQUEST:
        raise HTTPError(422, message=f"Provide 1-{MAX_CHANGES_PER_REQUEST} changes.")
    now = _now()
    rec = copy.deepcopy(doc["record"])
    events = []
    added = model.upgrade(rec)
    if added:
        events.append(_event("record_schema_upgraded", user_id, role, now, version_after=version + 1,
                             after={"added_unresolved": added}))
    for i, ch in enumerate(changes):
        try:
            ev = model.apply_change(rec, ch, str(user_id), now.isoformat())
        except model.ChangeError as e:
            raise HTTPError(422, message=f"Change {i} rejected: {e}.")
        events.append(_event(ev.pop("type"), user_id, role, now, version_after=version + 1, **ev))
    updated = repository.update_draft(record_id, version,
                                      {"record": rec, "updated_by": str(user_id), "updated_at": now},
                                      events)
    if updated is None:
        _conflict_or_missing(record_id, version)
    return serialize(updated, role=role)


def _require_approver(role):
    if role not in APPROVER_ROLES:
        raise HTTPError(403, message="You do not have permission to perform this action.")


def approve(record_id, data, user_id, role):
    doc = _load(record_id, user_id, role)
    _require_approver(role)
    version = data["version"]
    if doc.get("status") != "draft":
        _conflict_or_missing(record_id, version)
    rec = copy.deepcopy(doc["record"])
    model.upgrade(rec)          # an older draft cannot be approved without the new fields
    problems = model.approval_problems(rec)
    if problems:
        raise HTTPError(422, message="Record cannot be approved: some fields are unresolved or unverified.",
                        detail={"problems": problems})
    now = _now()
    approval = {"approved_by": str(user_id), "approver_role": role, "approved_at": now.isoformat()}
    ev = _event("record_approved", user_id, role, now, version_after=version + 1,
                after={"summary": model.summarize(doc["record"])})
    updated = repository.update_draft(record_id, version,
                                      {"status": "approved", "approval": approval,
                                       "updated_by": str(user_id), "updated_at": now}, [ev])
    if updated is None:
        _conflict_or_missing(record_id, version)
    return serialize(updated, role=role)


def reject(record_id, data, user_id, role):
    doc = _load(record_id, user_id, role)
    _require_approver(role)
    version, reason = data["version"], (data.get("reason") or "").strip()
    if not reason or len(reason) > 500:
        raise HTTPError(422, message="A rejection reason (1-500 characters) is required.")
    if doc.get("status") != "draft":
        _conflict_or_missing(record_id, version)
    now = _now()
    rejection = {"rejected_by": str(user_id), "rejector_role": role, "rejected_at": now.isoformat(),
                 "reason": reason}
    ev = _event("record_rejected", user_id, role, now, version_after=version + 1, after={"reason": reason})
    updated = repository.update_draft(record_id, version,
                                      {"status": "rejected", "rejection": rejection,
                                       "updated_by": str(user_id), "updated_at": now}, [ev])
    if updated is None:
        _conflict_or_missing(record_id, version)
    return serialize(updated, role=role)
