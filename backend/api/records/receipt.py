"""
Server-signed extraction receipts (H1).

The extraction response travels through the browser before a draft record is
created from it. To keep "machine value" meaning "what the server's OCR
produced", the extraction endpoint attaches a receipt: an HMAC over the
extraction payload, the upload's SHA-256 (source document identifier), the
issue time and the requesting user. Draft creation accepts machine values
only with a valid, unexpired receipt issued to the same user.

No database write happens during extraction; the receipt is stateless.
"""

import hashlib
import hmac
import json
import os
from datetime import datetime, timedelta, timezone

EXCLUDED_KEYS = ("details", "extraction_receipt")


DEV_DEFAULT_SECRET = "dev-secret-key-change-in-production-min-32-chars"
MIN_KEY_LENGTH = 32


class ReceiptKeyError(RuntimeError):
    pass


def _is_production():
    """Hosted (production or staging): the development default secret is refused."""
    return bool(os.getenv("RENDER")) or os.getenv("DOCUCHAIN_ENV", "").strip().lower() in ("production", "staging")


def key_status() -> dict:
    """Which secret signs receipts, and whether it is acceptable here (no secret is returned)."""
    from config import Config
    own = os.getenv("DOCUCHAIN_RECEIPT_KEY")
    if own:
        ok = len(own) >= MIN_KEY_LENGTH
        return {"source": "DOCUCHAIN_RECEIPT_KEY", "ok": ok,
                "problem": None if ok else f"DOCUCHAIN_RECEIPT_KEY shorter than {MIN_KEY_LENGTH} characters"}
    jwt_secret = str(getattr(Config, "JWT_SECRET_KEY", "") or "")
    if not jwt_secret or (jwt_secret == DEV_DEFAULT_SECRET and _is_production()):
        return {"source": "JWT_SECRET_KEY", "ok": False,
                "problem": "no receipt key configured (development default secret in production)"}
    return {"source": "JWT_SECRET_KEY", "ok": True,
            "problem": "development default secret" if jwt_secret == DEV_DEFAULT_SECRET else None}


def _key() -> bytes:
    """
    Signing key. Prefer DOCUCHAIN_RECEIPT_KEY (>= 32 chars); otherwise derived
    from JWT_SECRET_KEY. The development default secret is REFUSED in
    production (RENDER or DOCUCHAIN_ENV=production): receipts would be forgeable.
    """
    st = key_status()
    if not st["ok"]:
        raise ReceiptKeyError(st["problem"])
    from config import Config
    secret = os.getenv("DOCUCHAIN_RECEIPT_KEY") or getattr(Config, "JWT_SECRET_KEY", "")
    return hashlib.sha256(("docuchain-extraction-receipt|" + str(secret)).encode()).digest()


def _normalize(obj):
    """JSON-stable form: integral floats become ints (85.0 and 85 survive a JS round trip differently)."""
    if isinstance(obj, float) and obj.is_integer():
        return int(obj)
    if isinstance(obj, dict):
        return {str(k): _normalize(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_normalize(v) for v in obj]
    return obj


def canonical(obj) -> bytes:
    return json.dumps(_normalize(obj), sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, default=str).encode("utf-8")


def payload_of(extraction: dict) -> dict:
    return {k: v for k, v in (extraction or {}).items() if k not in EXCLUDED_KEYS}


def _sign(fields: dict) -> str:
    return hmac.new(_key(), canonical(fields), hashlib.sha256).hexdigest()


def issue(extraction: dict, source_sha256: str = None, issued_to: str = None) -> dict:
    """
    Never raises: when no acceptable key is configured the receipt has no
    signature, extraction still works, and drafts can only be created manually.
    """
    fields = {
        "issued_at": datetime.now(timezone.utc).isoformat(),
        "issued_to": str(issued_to) if issued_to else None,
        "source_sha256": source_sha256,
        "payload_sha256": hashlib.sha256(canonical(payload_of(extraction))).hexdigest(),
        "receipt_version": 1,
    }
    try:
        return {**fields, "signature": _sign(fields)}
    except ReceiptKeyError as e:
        import logging
        logging.getLogger(__name__).error("extraction receipt not signed: %s", e)
        return {**fields, "signature": None, "error": "receipt signing is not configured on the server"}


class InvalidReceipt(ValueError):
    pass


def verify(extraction: dict, user_id: str, max_age_hours: float = None) -> dict:
    """Return the verified receipt fields, or raise InvalidReceipt (message is safe to show)."""
    rec = (extraction or {}).get("extraction_receipt")
    if not isinstance(rec, dict) or not rec.get("signature"):
        raise InvalidReceipt("extraction has no server receipt" +
                             (" (receipt signing is not configured on the server)"
                              if isinstance(rec, dict) and rec.get("error") else ""))
    try:
        _key()
    except ReceiptKeyError:
        raise InvalidReceipt("receipt signing is not configured on the server")
    fields = {k: rec.get(k) for k in ("issued_at", "issued_to", "source_sha256",
                                      "payload_sha256", "receipt_version")}
    if not hmac.compare_digest(_sign(fields), str(rec["signature"])):
        raise InvalidReceipt("extraction receipt signature is invalid")
    if hashlib.sha256(canonical(payload_of(extraction))).hexdigest() != fields["payload_sha256"]:
        raise InvalidReceipt("extraction content does not match its receipt")
    if fields["issued_to"] and str(fields["issued_to"]) != str(user_id):
        raise InvalidReceipt("extraction receipt was issued to another user")
    if max_age_hours is None:
        max_age_hours = float(os.getenv("DOCUCHAIN_RECEIPT_MAX_AGE_HOURS", "72"))
    try:
        issued = datetime.fromisoformat(fields["issued_at"])
    except (TypeError, ValueError):
        raise InvalidReceipt("extraction receipt has no valid issue time")
    if datetime.now(timezone.utc) - issued > timedelta(hours=max_age_hours):
        raise InvalidReceipt("extraction receipt has expired; extract the page again")
    return fields
