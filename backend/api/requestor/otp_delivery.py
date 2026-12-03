"""
Requestor sign-in switch and OTP email delivery (Resend).

Requestor sign-in is OFF unless DOCUCHAIN_REQUESTOR_LOGIN_ENABLED=true AND an
email sender is configured (RESEND_API_KEY and DOCUCHAIN_OTP_EMAIL_FROM). There
is no fallback that logs or returns the code: without real delivery, requestor
sign-in is simply unavailable (HTTP 503).

Codes are sent in a background thread, so the response time of the request
endpoint does not reveal whether an address has an account. Neither the code,
the API key nor the recipient address is ever logged.
"""

import json
import logging
import os
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

log = logging.getLogger(__name__)

RESEND_URL = "https://api.resend.com/emails"
SEND_TIMEOUT_S = 10

_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="otp-email")
_override = {"sender": None, "synchronous": False}


def login_enabled(env=None) -> bool:
    env = os.environ if env is None else env
    return env.get("DOCUCHAIN_REQUESTOR_LOGIN_ENABLED", "false").strip().lower() == "true"


class ResendSender:
    """Transactional email through the Resend HTTP API (no extra dependency)."""

    def __init__(self, api_key, sender):
        self._api_key = api_key
        self._sender = sender

    def send(self, to, code, ttl_minutes):
        body = {
            "from": self._sender,
            "to": [to],
            "subject": "Your DocuChain sign-in code",
            "text": (
                f"Your DocuChain sign-in code is {code}.\n\n"
                f"It expires in {ttl_minutes} minutes and can be used once.\n"
                "If you did not request it, you can ignore this email."
            ),
        }
        request = urllib.request.Request(
            RESEND_URL,
            data=json.dumps(body).encode("utf-8"),
            method="POST",
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
                "User-Agent": "docuchain-backend",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=SEND_TIMEOUT_S) as response:
                if response.status >= 300:
                    log.error("OTP email delivery failed: HTTP %s", response.status)
                    return False
                return True
        except urllib.error.HTTPError as e:
            log.error("OTP email delivery failed: HTTP %s", e.code)
        except Exception as e:  # network, timeout, TLS
            log.error("OTP email delivery failed: %s", type(e).__name__)
        return False


def get_sender(env=None):
    """The configured sender, or None (sign-in then stays unavailable)."""
    if _override["sender"] is not None:
        return _override["sender"]
    env = os.environ if env is None else env
    api_key = env.get("RESEND_API_KEY", "").strip()
    sender = env.get("DOCUCHAIN_OTP_EMAIL_FROM", "").strip()
    if api_key and sender:
        return ResendSender(api_key, sender)
    return None


def available(env=None) -> bool:
    return login_enabled(env) and get_sender(env) is not None


def dispatch(to, code, ttl_minutes):
    """Send in the background (synchronously when a test sender asks for it)."""
    sender = get_sender()
    if sender is None:
        return
    if _override["synchronous"]:
        sender.send(to, code, ttl_minutes)
    else:
        _executor.submit(sender.send, to, code, ttl_minutes)


def use_sender(sender, synchronous=True):
    """Tests only: replace the sender (None restores the configured one)."""
    _override["sender"] = sender
    _override["synchronous"] = synchronous if sender is not None else False


def log_startup_status(env=None):
    if not login_enabled(env):
        log.info("Requestor sign-in is disabled (DOCUCHAIN_REQUESTOR_LOGIN_ENABLED is not true)")
    elif get_sender(env) is None:
        log.warning("Requestor sign-in is enabled but no OTP email sender is configured "
                    "(RESEND_API_KEY / DOCUCHAIN_OTP_EMAIL_FROM); it stays unavailable")
