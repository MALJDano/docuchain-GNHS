from apiflask import APIBlueprint
from flask import make_response
from flask_jwt_extended import set_access_cookies, set_refresh_cookies, unset_jwt_cookies

from api.auth import service
from api.auth.schema import LoginIn, LoginOut, LogoutOut


bp = APIBlueprint(
    "auth",
    __name__,
    url_prefix="/api/auth",
)


@bp.post("/login")
@bp.input(LoginIn)
@bp.output(LoginOut)
def login(json_data):
    result = service.login(
        email=json_data["email"],
        password=json_data["password"],
    )

    response = make_response({
        # "access_token": result["access_token"],
        "message": "Login successful"
    })

    # set_refresh_cookies(
    #     response,
    #     result["refresh_token"],
    # )

    set_access_cookies(
        response,
        result["access_token"],
    )

    response.headers["Cache-Control"] = "no-store"

    return response

@bp.post("/logout")
@bp.output(LogoutOut)
def logout():

    response = make_response({
        "success": "Logout successful"
    })

    unset_jwt_cookies(response)

    return response