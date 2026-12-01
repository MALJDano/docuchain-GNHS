"""
Verified Form 137 record API (H1). See api/records/service.py for the rules.

    POST   /api/form137/records                    create draft (optionally from a signed extraction)
    GET    /api/form137/records                    list summaries (?status=&request_id=)
    GET    /api/form137/records/<id>               record (+ approval_check while draft)
    PATCH  /api/form137/records/<id>               apply changes {version, changes:[...]}
    POST   /api/form137/records/<id>/approve       {version}
    POST   /api/form137/records/<id>/reject        {version, reason}
    GET    /api/form137/records/<id>/audit         append-only event history
"""

from apiflask import APIBlueprint
from flask import g
from flask_jwt_extended import get_jwt_identity

from api.authz import EXTRACTION_ROLES, roles_required
from api.records import service
from api.records.schema import ApproveIn, ChangesIn, CreateRecordIn, ListQuery, RejectIn

bp = APIBlueprint("form137_records", __name__, url_prefix="/api/form137/records")


def _who():
    return get_jwt_identity(), g.current_staff_role


@bp.post("")
@bp.doc(security="bearerAuth")
@roles_required(EXTRACTION_ROLES)
@bp.input(CreateRecordIn)
def create_record(json_data):
    record, created = service.create_draft(json_data, *_who())
    return record, (201 if created else 200)


@bp.get("")
@bp.doc(security="bearerAuth")
@roles_required(EXTRACTION_ROLES)
@bp.input(ListQuery, location="query")
def list_records(query_data):
    return {"records": service.list_records(*_who(), **query_data)}


@bp.get("/<record_id>")
@bp.doc(security="bearerAuth")
@roles_required(EXTRACTION_ROLES)
def get_record(record_id):
    return service.get(record_id, *_who())


@bp.patch("/<record_id>")
@bp.doc(security="bearerAuth")
@roles_required(EXTRACTION_ROLES)
@bp.input(ChangesIn)
def patch_record(record_id, json_data):
    return service.apply_changes(record_id, json_data, *_who())


@bp.post("/<record_id>/approve")
@bp.doc(security="bearerAuth")
@roles_required(EXTRACTION_ROLES)
@bp.input(ApproveIn)
def approve_record(record_id, json_data):
    return service.approve(record_id, json_data, *_who())


@bp.post("/<record_id>/reject")
@bp.doc(security="bearerAuth")
@roles_required(EXTRACTION_ROLES)
@bp.input(RejectIn)
def reject_record(record_id, json_data):
    return service.reject(record_id, json_data, *_who())


@bp.get("/<record_id>/audit")
@bp.doc(security="bearerAuth")
@roles_required(EXTRACTION_ROLES)
def get_audit(record_id):
    return service.get_audit(record_id, *_who())
