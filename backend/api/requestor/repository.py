from datetime import datetime

from bson import ObjectId

from mongodb import db

def create(data):
    now = datetime.utcnow()

    data["created_at"] = now
    data["updated_at"] = now

    result = db.requestors.insert_one(data)

    return str(result.inserted_id)

def find_by_id(user_id):
    return db.requestors.find_one(
        {"_id": ObjectId(user_id)}
    )

def find_by_email(email):
    return db.requestors.find_one(
        {"email": email}
    )

def save_otp(
    user_id,
    otp,
    otp_expires_at,
):
    db.requestors.update_one(
        {"_id": ObjectId(user_id)},
        {
            "$set": {
                "otp": otp,
                "otp_expires_at": otp_expires_at,
                "updated_at": datetime.utcnow(),
            }
        },
    )

def clear_otp(user_id):
    db.requestors.update_one(
        {"_id": ObjectId(user_id)},
        {
            "$set": {
                "otp": "",
                "otp_expires_at": datetime(1970, 1, 1),
                "updated_at": datetime.utcnow(),
            }
        },
    )