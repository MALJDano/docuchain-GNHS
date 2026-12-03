from datetime import datetime, timezone

from bson import ObjectId
from pymongo import ReturnDocument

from mongodb import db

# Fields of the current OTP. The legacy plain-text `otp` field is always
# removed and never read.
_OTP_FIELDS = {"otp": "", "otp_hash": "", "otp_expires_at": "", "otp_attempts": ""}


def _now():
    return datetime.now(timezone.utc)


def create(data):
    """Create a requestor account (Admin action only; sign-in never creates accounts)."""
    now = _now()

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


def issue_otp(user_id, *, previous_sent_at, otp_hash, expires_at, sent_at, window_start, window_count):
    """
    Store a new hashed OTP, resetting the attempt counter. Optimistic: only
    applies if `otp_sent_at` is still the value the caller read, so two
    concurrent requests cannot both pass the cooldown. Returns True if stored.
    """
    result = db.requestors.update_one(
        {"_id": ObjectId(user_id), "otp_sent_at": previous_sent_at},
        {
            "$set": {
                "otp_hash": otp_hash,
                "otp_expires_at": expires_at,
                "otp_attempts": 0,
                "otp_sent_at": sent_at,
                "otp_window_start": window_start,
                "otp_window_count": window_count,
                "updated_at": _now(),
            },
            "$unset": {"otp": ""},
        },
    )
    return result.modified_count == 1


def register_attempt(user_id, *, now, max_attempts):
    """
    Atomically count one verification attempt against a live OTP. Returns the
    updated document, or None when there is no usable OTP (none, expired, or
    attempts exhausted).
    """
    return db.requestors.find_one_and_update(
        {
            "_id": ObjectId(user_id),
            "otp_hash": {"$type": "string"},
            "otp_expires_at": {"$gt": now},
            "otp_attempts": {"$lt": max_attempts},
        },
        {"$inc": {"otp_attempts": 1}},
        return_document=ReturnDocument.AFTER,
    )


def consume_otp(user_id, otp_hash):
    """One-time use: clear the OTP only if it is still the one that was checked."""
    result = db.requestors.update_one(
        {"_id": ObjectId(user_id), "otp_hash": otp_hash},
        {"$unset": _OTP_FIELDS, "$set": {"updated_at": _now()}},
    )
    return result.modified_count == 1


def clear_otp(user_id):
    db.requestors.update_one(
        {"_id": ObjectId(user_id)},
        {"$unset": _OTP_FIELDS, "$set": {"updated_at": _now()}},
    )
