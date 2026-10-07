from bson import ObjectId

from mongodb import db
from werkzeug.security import check_password_hash


def get_by_email(email: str):
    return db.users.find_one({
        "email": email,
    })

def find_by_id(user_id):
    return db.users.find_one(
        {"_id": ObjectId(user_id)}
    )

def check_password(user, password: str) -> bool:

    return check_password_hash(
        user["password"],
        password,
    )