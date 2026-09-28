from apiflask import Schema
from apiflask.fields import String, DateTime


class GetAllRequestsOut(Schema):
  _id = String()
  requestor_id = String()
  lrn = String()
  name = String()
  status = String()
  academic_year = String()
  created_at = DateTime()