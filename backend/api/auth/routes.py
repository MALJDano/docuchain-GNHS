from apiflask import APIBlueprint
from flask import current_app, make_response, request
from flask_jwt_extended import (decode_token, get_jwt, get_jwt_identity, jwt_required, set_access_cookies,
                                set_refresh_cookies, unset_jwt_cookies, verify_jwt_in_request)
from flask_jwt_extended.exceptions import JWTExtendedException
from jwt.exceptions import PyJWTError
from pymongo.errors import PyMongoError

from api.auth import revocation, service
from api.auth.schema import LoginIn, LoginOut, LogoutOut, MeOut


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
        "access_token": result["access_token"],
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
    """
    Revoke this session server-side, then clear the cookies.

    The session is revoked only when the request is authenticated the usual
    way (Bearer header, or cookie plus X-CSRF-TOKEN), so the CSRF protection of
    cookie sessions is kept. Logging out without a valid token still clears the
    cookies and succeeds (idempotent), but revokes nothing.

    If the revocation store (MongoDB) is unavailable, the cookies are still
    cleared and the client gets 503: this device is signed out, but the token
    could not be revoked server-side.
    """
    store_failed = False
    try:
        verify_jwt_in_request(optional=True)
        payload = get_jwt() or None
    except (JWTExtendedException, PyJWTError):
        payload = None       # missing CSRF, expired, malformed or already revoked
    except PyMongoError:
        payload, store_failed = None, True

    if payload:
        try:
            revocation.revoke_payload(payload)
            # The same login may also be present as a cookie (the frontend sends the
            # Bearer header AND the cookie): revoke that copy too if it is a
            # different valid token of the same user.
            cookie_token = request.cookies.get(current_app.config["JWT_ACCESS_COOKIE_NAME"])
            if cookie_token:
                try:
                    other = decode_token(cookie_token)
                except (JWTExtendedException, PyJWTError):
                    other = None
                if other and other.get("jti") != payload.get("jti") and other.get("sub") == payload.get("sub"):
                    revocation.revoke_payload(other)
        except PyMongoError:
            store_failed = True

    if store_failed:
        current_app.logger.error("logout: revocation store unavailable; cookies cleared, token not revoked")
        response = make_response({
            "message": "Signed out on this device, but the session could not be revoked. Please try again."
        })
        response.status_code = 503
    else:
        response = make_response({
            "success": "Logout successful"
        })

    unset_jwt_cookies(response)
    response.headers["Cache-Control"] = "no-store"

    return response

@bp.get("/me")
@bp.output(MeOut)
@jwt_required()
def me():
    user_id = get_jwt_identity()
    return service.get_current_user(user_id=user_id)