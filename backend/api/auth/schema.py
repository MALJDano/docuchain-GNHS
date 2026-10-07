from apiflask import Schema
from apiflask.fields import String


class LoginIn(Schema):
    email = String(required=True)
    password = String(required=True, load_only=True)


class LoginOut(Schema):
    # access_token = String()
    message = String(required=True)

class MeOut(Schema):
    email = String(required=True)
    role = String(required=True)

class LogoutOut(Schema):
    success = String(required=True)