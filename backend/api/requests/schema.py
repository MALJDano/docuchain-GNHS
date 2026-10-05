from apiflask import Schema
from apiflask.fields import String, DateTime


class GetAllRequestsOut(Schema):
  _id = String()
  requestor = String()
  lrn = String()
  name = String()
  status = String()
  academic_year = String()
  created_at = DateTime()
  purpose = String()
  comments = String()

class CreateRequestIn(Schema):
  lrn = String(required=True)
  name = String(required=True)
  purpose = String(required=True)
  academic_year_start = String(required=True)
  academic_year_end = String(required=True)

class CreateRequestOut(Schema):
    _id = String()
    requestor_id = String()
    lrn = String()
    name = String()
    status = String()
    academic_year = String()
    created_at = DateTime()
    purpose = String()