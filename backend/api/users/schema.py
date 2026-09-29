from apiflask import Schema
from apiflask.fields import String, Email, DateTime, Boolean

class GetUserOut(Schema):
    _id = String()
    email = Email()
    role = String()
    is_active = Boolean()
    created_at = DateTime()
    updated_at = DateTime()

class CreateUserIn(Schema):
    email = Email(required=True)
    password = String(required=True, load_only=True)
    confirm_password = String(required=True, load_only=True)
    role = String(required=True)


class EditUserIn(Schema):
    email = Email(required=True)
    password = String(load_only=True)
    confirm_password = String(load_only=True)
    role = String()
    is_active = Boolean()