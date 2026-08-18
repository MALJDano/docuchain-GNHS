from apiflask import Schema
from apiflask.fields import String, Email, DateTime, Boolean

class GetUserOut(Schema):
    id = String()
    email = Email()
    role = String()
    is_active = Boolean()
    created_at = DateTime()
    updated_at = DateTime()