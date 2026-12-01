from apiflask import Schema
from apiflask.fields import Dict, Integer, List, String
from marshmallow import RAISE, validate


class _Strict(Schema):
    class Meta:
        unknown = RAISE        # e.g. a client-supplied verified_by / approved_at is refused


class CreateRecordIn(_Strict):
    extraction = Dict(load_default=None, allow_none=True)
    request_id = String(load_default=None, allow_none=True, validate=validate.Length(max=64))
    period_count = Integer(load_default=4)
    # Idempotency: repeated create requests with the same key (per user)
    # return the same draft. Defaults to the receipt signature for extractions.
    client_request_id = String(load_default=None, allow_none=True,
                               validate=validate.Regexp(r"^[A-Za-z0-9_-]{8,64}$"))


class ChangesIn(_Strict):
    version = Integer(required=True, validate=validate.Range(min=1))
    changes = List(Dict(), required=True)


class ApproveIn(_Strict):
    version = Integer(required=True, validate=validate.Range(min=1))


class RejectIn(_Strict):
    version = Integer(required=True, validate=validate.Range(min=1))
    reason = String(required=True)


class ListQuery(_Strict):
    status = String(load_default=None, validate=validate.OneOf(["draft", "approved", "rejected"]))
    request_id = String(load_default=None)
