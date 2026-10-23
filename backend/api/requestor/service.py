from datetime import datetime, timedelta, timezone

from flask import jsonify
from flask_jwt_extended import create_access_token, set_access_cookies
from api.requestor.repository import find_by_email, create, find_by_id, save_otp, clear_otp

def login(data):


    user = find_by_email(
        data["email"]
    )

    expires_at = (
        datetime.now(timezone.utc)
        + timedelta(minutes=5)
    ).isoformat()

    # otp = f"{secrets.randbelow(1000000):06d}"
    otp = "123123"

    if not user:

        user_id = create(
            {
                "email": data["email"],
                "otp": otp,
                "otp_expires_at": expires_at,
            }
        )

        user = find_by_id(user_id)

    save_otp(
        str(user["_id"]),
        otp,
        expires_at,
    )


    return {
        "id": user["_id"]
    }

def verify_otp(data):

    user = find_by_email(
        data["email"]
    )

    if not user:
        raise ValueError("User not found")

    stored_otp = user.get("otp")
    expires_at = user.get("otp_expires_at")

    if not stored_otp or not expires_at:
        raise ValueError("No active OTP found")

    if stored_otp != data["otp"]:
        raise ValueError("Invalid OTP")

    if (
        datetime.now(timezone.utc)
        > datetime.fromisoformat(expires_at)
    ):
        raise ValueError("OTP has expired")

    clear_otp(
        str(user["_id"])
    )


    token = create_access_token(
        identity=str(user["_id"]),
        additional_claims={
            "email": user["email"],
            "role": "Requestor",
        },
    )

    resp = jsonify({"success": True, "access_token": token})
    set_access_cookies(resp, token)

    return resp