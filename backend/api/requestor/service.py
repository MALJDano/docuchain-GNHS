"""
Requestor sign-in by one-time code (OTP) sent by email.

  * 6-digit codes from `secrets` (cryptographically random).
  * Stored only as an HMAC (keyed by a server secret, bound to the account), so
    a database reader cannot brute-force the 10^6 code space offline; compared
    with hmac.compare_digest.
  * Expire after OTP_TTL_MINUTES, single use (consumed atomically), at most
    OTP_MAX_ATTEMPTS verification attempts, then the code is void.
  * Resend cooldown and an hourly per-account cap (in MongoDB), plus per-client
    address limits (in process) on both endpoints.
  * Responses never reveal whether an address has an account, and sign-in
    never creates accounts (an Admin creates requestor accounts).
  * Disabled unless DOCUCHAIN_REQUESTOR_LOGIN_ENABLED=true and an email sender
    is configured (otp_delivery).
"""

import hashlib
import hmac
import os
import re
import secrets
from datetime import datetime, timedelta, timezone

from apiflask import HTTPError
from flask import jsonify, request
from flask_jwt_extended import create_access_token, set_access_cookies

from api.ratelimit import SlidingWindowLimiter
from api.requestor import otp_delivery
from api.requestor import repository

OTP_LENGTH = 6
OTP_TTL_MINUTES = int(os.getenv("DOCUCHAIN_OTP_TTL_MINUTES", "10"))
OTP_MAX_ATTEMPTS = 5
OTP_RESEND_COOLDOWN = timedelta(seconds=int(os.getenv("DOCUCHAIN_OTP_RESEND_COOLDOWN_S", "60")))
OTP_MAX_SENDS_PER_HOUR = int(os.getenv("DOCUCHAIN_OTP_MAX_SENDS_PER_HOUR", "5"))

REQUEST_SENT_MESSAGE = "If this email address is registered, a sign-in code has been sent to it."
INVALID_CODE_MESSAGE = "The code is invalid or has expired. Request a new code and try again."
UNAVAILABLE_MESSAGE = "Requestor sign-in is currently unavailable."
TOO_MANY_MESSAGE = "Too many attempts. Please wait a few minutes and try again."

# Per client address, per process (see api/ratelimit.py).
request_limiter = SlidingWindowLimiter(limit=10, window_seconds=15 * 60)
verify_limiter = SlidingWindowLimiter(limit=20, window_seconds=15 * 60)

_CODE_RE = re.compile(r"^\d{6}$")


def _now():
    return datetime.now(timezone.utc)


def _aware(value):
    """MongoDB returns naive UTC datetimes."""
    if isinstance(value, datetime) and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def normalize_email(email):
    return str(email or "").strip().lower()


def _hmac_key():
    from config import Config
    secret = os.getenv("DOCUCHAIN_OTP_KEY") or str(getattr(Config, "JWT_SECRET_KEY", ""))
    return hashlib.sha256(("docuchain-requestor-otp|" + secret).encode("utf-8")).digest()


def hash_code(user_id, code):
    message = f"{user_id}:{code}".encode("utf-8")
    return hmac.new(_hmac_key(), message, hashlib.sha256).hexdigest()


def generate_code():
    return f"{secrets.randbelow(10 ** OTP_LENGTH):0{OTP_LENGTH}d}"


def _require_available():
    if not otp_delivery.available():
        raise HTTPError(503, message=UNAVAILABLE_MESSAGE)


def _client_key():
    return request.remote_addr or "unknown"


def _active(user):
    return bool(user) and user.get("is_active", True) is not False


def login(data):
    """Request a code. Same response whether or not the address has an account."""
    _require_available()
    if not request_limiter.allow(_client_key()):
        raise HTTPError(429, message=TOO_MANY_MESSAGE)

    user = repository.find_by_email(normalize_email(data["email"]))
    if _active(user):
        _issue_code(user)
    return {"message": REQUEST_SENT_MESSAGE}


def _issue_code(user):
    now = _now()
    previous_sent_at = user.get("otp_sent_at")
    sent_at = _aware(previous_sent_at)
    if sent_at and now - sent_at < OTP_RESEND_COOLDOWN:
        return False                                  # cooldown: silently no new code

    window_start = _aware(user.get("otp_window_start"))
    window_count = int(user.get("otp_window_count") or 0)
    if not window_start or now - window_start >= timedelta(hours=1):
        window_start, window_count = now, 0
    if window_count >= OTP_MAX_SENDS_PER_HOUR:
        return False                                  # hourly cap reached

    user_id = str(user["_id"])
    code = generate_code()
    stored = repository.issue_otp(
        user_id,
        previous_sent_at=previous_sent_at,
        otp_hash=hash_code(user_id, code),
        expires_at=now + timedelta(minutes=OTP_TTL_MINUTES),
        sent_at=now,
        window_start=window_start,
        window_count=window_count + 1,
    )
    if stored:
        otp_delivery.dispatch(user["email"], code, OTP_TTL_MINUTES)
    return stored


def verify_otp(data):
    _require_available()
    if not verify_limiter.allow(_client_key()):
        raise HTTPError(429, message=TOO_MANY_MESSAGE)

    code = str(data.get("otp") or "").strip()
    user = repository.find_by_email(normalize_email(data["email"]))
    if not _active(user) or not _CODE_RE.match(code):
        hash_code("000000000000000000000000", code)   # similar work on every path
        raise HTTPError(400, message=INVALID_CODE_MESSAGE)

    user_id = str(user["_id"])
    current = repository.register_attempt(user_id, now=_now(), max_attempts=OTP_MAX_ATTEMPTS)
    if not current:
        raise HTTPError(400, message=INVALID_CODE_MESSAGE)

    stored_hash = current.get("otp_hash") or ""
    if not hmac.compare_digest(stored_hash, hash_code(user_id, code)):
        if int(current.get("otp_attempts") or 0) >= OTP_MAX_ATTEMPTS:
            repository.clear_otp(user_id)             # attempts exhausted: the code is void
        raise HTTPError(400, message=INVALID_CODE_MESSAGE)

    if not repository.consume_otp(user_id, stored_hash):
        raise HTTPError(400, message=INVALID_CODE_MESSAGE)   # already used concurrently

    token = create_access_token(
        identity=user_id,
        additional_claims={
            "email": user["email"],
            "role": "Requestor",
        },
    )

    resp = jsonify({"success": True, "access_token": token})
    set_access_cookies(resp, token)
    resp.headers["Cache-Control"] = "no-store"

    return resp


def create_requestor(email):
    """Admin action: register a requestor account so that it can sign in."""
    email = normalize_email(email)
    if repository.find_by_email(email):
        raise HTTPError(409, message="A requestor with this email already exists")
    user_id = repository.create({"email": email, "is_active": True})
    return {"id": user_id, "email": email}
