from apiflask import HTTPError
from flask_jwt_extended import (
    create_access_token,
    create_refresh_token,
)

from api.auth import repository as auth_repository
from api.requestor import repository as requestor_repository


def login(email: str, password: str):
    user = auth_repository.get_by_email(email)

    if not user:
        raise HTTPError(
            401,
            message="Invalid email or password",
        )

    if not user.get("is_active", True):
        raise HTTPError(
            403,
            message="User account is inactive",
        )

    if not auth_repository.check_password(user, password):
        raise HTTPError(
            401,
            message="Invalid email or password",
        )

    user_id = str(user["_id"])

    access_token = create_access_token(
        identity=user_id,
    )

    refresh_token = create_refresh_token(
        identity=user_id,
    )

    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
    }

def get_current_user(user_id):
    user = auth_repository.find_by_id(user_id)

    if user:
        return {
            "email": user["email"],
            "role": user["role"],
        }

    user = requestor_repository.find_by_id(user_id)

    if user:
        return {
            "email": user["email"],
            "role": "Requestor",
        }

    raise HTTPError(
        401,
        message="User not authenticated",
    )
