from apiflask import Schema
from apiflask.fields import String, Email, Enum as EnumField

class RequestorLogin(Schema):
  email = Email(required=True)

class RequestorLoginRes(Schema):
  # Generic: never reveals whether the address has an account.
  message = String()

class RequestorVerifyOtp(Schema):
  email = Email(required=True)
  otp = String(required=True)


class CreateRequestorIn(Schema):
  email = Email(required=True)


class CreateRequestorOut(Schema):
  id = String()
  email = String()
