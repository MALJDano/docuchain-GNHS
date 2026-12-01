"""
form137_records repository (H1), following api/requests/repository.py.

Integrity properties enforced here:
  - Optimistic concurrency: every update matches {_id, version, status: draft}
    and increments version; a stale version updates nothing.
  - Append-only audit: events are added with $push in the SAME atomic
    single-document update as the change they describe. There is no function
    that removes or rewrites audit events, and no generic update.
  - Approved / rejected records are never matched by an update (status filter).
"""

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ReturnDocument

COLLECTION = "form137_records"

# Indexes match the queries below (list_summaries filters, idempotent create).
INDEXES = [
    ([("created_by", 1), ("updated_at", -1)], {"name": "created_by_updated"}),
    ([("status", 1), ("updated_at", -1)], {"name": "status_updated"}),
    ([("request_id", 1)], {"name": "request_id", "sparse": True}),
    ([("created_by", 1), ("idempotency_key", 1)],
     {"name": "idempotent_create", "unique": True,
      "partialFilterExpression": {"idempotency_key": {"$type": "string"}}}),
]
_indexed = {"done": False}
_db_override = {"db": None}      # isolated test database (integration tests only)


def _col():
    if _db_override["db"] is not None:
        col = _db_override["db"][COLLECTION]
    else:
        from mongodb import db
        col = db[COLLECTION]
    if not _indexed["done"]:
        ensure_indexes(col)
    return col


def ensure_indexes(col=None):
    """Idempotent; failures are logged, never block a request."""
    import logging
    col = col if col is not None else _col()
    try:
        for keys, opts in INDEXES:
            col.create_index(keys, **opts)
        _indexed["done"] = True
    except Exception as e:  # pragma: no cover - depends on the server
        logging.getLogger(__name__).error("form137_records index creation failed: %s", type(e).__name__)


def use_database(db):
    """Point the repository at another database (integration tests only)."""
    _db_override["db"] = db
    _indexed["done"] = False


def _oid(record_id):
    try:
        return ObjectId(str(record_id))
    except (InvalidId, TypeError):
        return None


class DuplicateDraft(Exception):
    """An idempotent create raced with an identical one; carries the existing doc."""

    def __init__(self, existing):
        super().__init__("duplicate idempotency key")
        self.existing = existing


def insert(doc):
    from pymongo.errors import DuplicateKeyError
    try:
        res = _col().insert_one(doc)
    except DuplicateKeyError:
        raise DuplicateDraft(find_by_idempotency(doc.get("created_by"), doc.get("idempotency_key")))
    return _col().find_one({"_id": res.inserted_id})


def find_by_idempotency(created_by, key):
    if not key:
        return None
    return _col().find_one({"created_by": str(created_by), "idempotency_key": key})


def find_by_id(record_id):
    oid = _oid(record_id)
    return _col().find_one({"_id": oid}) if oid else None


def list_summaries(query, limit=100):
    projection = {"record": 0, "machine_extraction": 0, "audit": 0}
    return list(_col().find(query, projection).sort("updated_at", -1).limit(int(limit)))


def update_draft(record_id, expected_version, set_fields, events):
    """
    Atomically apply `set_fields`, bump the version and append `events`, only
    if the record is still a draft at `expected_version`. Returns the updated
    document, or None when nothing matched (caller distinguishes 404/409).
    """
    oid = _oid(record_id)
    if not oid:
        return None
    return _col().find_one_and_update(
        {"_id": oid, "version": int(expected_version), "status": "draft"},
        {"$set": set_fields, "$inc": {"version": 1}, "$push": {"audit": {"$each": list(events)}}},
        return_document=ReturnDocument.AFTER,
    )
