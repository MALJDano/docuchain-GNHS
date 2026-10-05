from apiflask import Schema
from apiflask.fields import String, Email, Enum as EnumField

class RequestorLogin(Schema):
  email = Email(required=True)

class RequestorLoginRes(Schema):
  id = String()

class RequestorVerifyOtp(Schema):
  email = Email(required=True)
  otp = String(required=True)