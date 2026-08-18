from mongodb import db
from werkzeug.security import check_password_hash


def get_by_email(email: str):
    return db.users.find_one({
        "email": email,
    })


def check_password(user, password: str) -> bool:

    return check_password_hash(
        user["password"],
        password,
    )