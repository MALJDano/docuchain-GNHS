"""
Server-side JWT revocation (per session).

Every access token carries a unique `jti`. Logging out records that jti in
the `revoked_tokens` collection; app.py registers `is_revoked` as
flask-jwt-extended's token_in_blocklist_loader, so a revoked token is refused
on EVERY protected endpoint, whether it arrives as a cookie or as a manually
supplied `Authorization: Bearer` header.

Design:
  - Per session: only the logged-out token's jti is revoked. Other sessions
    of the same user (other browsers / devices) keep working.
  - Bounded storage: each entry stores the token's own expiry, and a TTL
    index (expireAfterSeconds=0) lets MongoDB delete it once the token would
    have expired anyway. Entries never accumulate beyond the live tokens.
  - Fail closed: a token without a jti is treated as revoked, and a database
    error during the check propagates (the request fails) instead of letting
    a possibly revoked token through.
  - Nothing secret is stored: only the jti (a random id), the user id, token
    type and timestamps. The token itself is never stored or logged.

The store is swappable (`use_store`) so unit tests can run without MongoDB;
integration tests point it at an isolated local test database.
"""

import logging
from datetime import datetime, timedelta, timezone

COLLECTION = "revoked_tokens"
TTL_INDEX = "expires_at_ttl"
FALLBACK_LIFETIME = timedelta(days=30)   # = JWT_REFRESH_TOKEN_EXPIRES, the longest token lifetime

log = logging.getLogger(__name__)


def _expiry(payload):
    exp = payload.get("exp")
    if exp is None:
        return None
    return datetime.fromtimestamp(int(exp), tz=timezone.utc)


class MongoRevocationStore:
    """Revoked jtis in MongoDB; _id is the jti, so a jti is stored at most once."""

    def __init__(self, db=None):
        self._db = db
        self._indexed = False

    def _col(self):
        db = self._db
        if db is None:
            from mongodb import db as app_db
            db = app_db
        col = db[COLLECTION]
        if not self._indexed:
            self.ensure_indexes(col)
        return col

    def ensure_indexes(self, col=None):
        """Idempotent; an index failure is logged and never blocks a logout."""
        col = col if col is not None else self._col()
        try:
            col.create_index([("expires_at", 1)], name=TTL_INDEX, expireAfterSeconds=0)
            self._indexed = True
        except Exception as e:  # pragma: no cover - depends on the server
            log.error("revoked_tokens TTL index creation failed: %s", type(e).__name__)

    def revoke(self, jti, *, user_id, token_type, expires_at, revoked_at):
        self._col().update_one(
            {"_id": jti},
            {"$setOnInsert": {"user_id": user_id, "token_type": token_type,
                              "revoked_at": revoked_at, "expires_at": expires_at}},
            upsert=True,
        )

    def is_revoked(self, jti):
        return self._col().find_one({"_id": jti}, {"_id": 1}) is not None


class MemoryRevocationStore:
    """In-process store for unit tests (pytest installs one per test, see conftest.py)."""

    def __init__(self):
        self.entries = {}

    def revoke(self, jti, *, user_id, token_type, expires_at, revoked_at):
        self.entries.setdefault(jti, {"user_id": user_id, "token_type": token_type,
                                      "revoked_at": revoked_at, "expires_at": expires_at})

    def is_revoked(self, jti):
        return jti in self.entries


_store = {"store": None}


def get_store():
    if _store["store"] is None:
        _store["store"] = MongoRevocationStore()
    return _store["store"]


def use_store(store):
    """Swap the store (tests only). None restores the default MongoDB store."""
    _store["store"] = store


def revoke_payload(payload):
    """Revoke the session a decoded JWT payload belongs to. Returns True if it had a jti."""
    jti = payload.get("jti")
    if not jti:
        return False
    now = datetime.now(timezone.utc)
    get_store().revoke(
        jti,
        user_id=str(payload.get("sub", "")),
        token_type=payload.get("type", "access"),
        # A token without exp would otherwise leave an entry the TTL index never
        # removes; bound it by the longest lifetime this app issues.
        expires_at=_expiry(payload) or now + FALLBACK_LIFETIME,
        revoked_at=now,
    )
    return True


def is_revoked(jwt_header, jwt_payload):
    """token_in_blocklist_loader: True means the token is refused."""
    jti = jwt_payload.get("jti")
    if not jti:
        return True        # fail closed: every token this app issues has a jti
    return get_store().is_revoked(jti)
