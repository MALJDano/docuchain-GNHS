from apiflask import APIBlueprint

from api.requestor import service

from .schema import (
    RequestorLogin,
    RequestorLoginRes,
    RequestorVerifyOtp,
)

bp = APIBlueprint(
    "requestor",
    __name__,
    url_prefix="/api/requestor",
)

@bp.post("/login")
@bp.input(RequestorLogin)
@bp.output(RequestorLoginRes)
def login(json_data):
    return service.login(json_data)


@bp.post("/verify-otp")
@bp.input(RequestorVerifyOtp)
def verify_otp(json_data):
    return service.verify_otp(json_data)