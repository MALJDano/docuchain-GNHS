#!/usr/bin/env python3
"""
Regression tests: requestor sign-in by one-time code (staging readiness A).

Before: every code was the constant "123123", nothing was emailed, codes were
stored in plain text with no attempt or request limits, the response revealed
the account id, and any email address created an account.

Unit tests drive the real routes with an in-memory requestor repository and a
recording email sender (no network, no database). TestRequestorRepositoryMongo
checks the atomic MongoDB operations against a throwaway LOCAL test database
(DOCUCHAIN_TEST_MONGO_URI). Synthetic addresses only (*.test).
"""

import copy
import hmac
import os
import re
import sys
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
import unittest.mock
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

from flask_jwt_extended import create_access_token, decode_token  # noqa: E402

import mongodb  # noqa: E402
from api.requestor import otp_delivery, service  # noqa: E402
from app import app  # noqa: E402

ALICE = "requestor.alice@docuchain.test"
ENABLED = {"DOCUCHAIN_REQUESTOR_LOGIN_ENABLED": "true"}


class FakeRequestorRepository:
    """In-memory stand-in with the same semantics as api/requestor/repository.py."""

    def __init__(self):
        self.docs = {}

    def add(self, email, **extra):
        user_id = uuid.uuid4().hex[:24]
        self.docs[user_id] = {"_id": user_id, "email": email, **extra}
        return user_id

    def create(self, data):
        return self.add(data.pop("email"), **data)

    def find_by_email(self, email):
        for doc in self.docs.values():
            if doc["email"] == email:
                return copy.deepcopy(doc)
        return None

    def find_by_id(self, user_id):
        return copy.deepcopy(self.docs.get(str(user_id)))

    def issue_otp(self, user_id, *, previous_sent_at, otp_hash, expires_at, sent_at, window_start, window_count):
        doc = self.docs[user_id]
        if doc.get("otp_sent_at") != previous_sent_at:
            return False
        doc.pop("otp", None)
        doc.update(otp_hash=otp_hash, otp_expires_at=expires_at, otp_attempts=0, otp_sent_at=sent_at,
                   otp_window_start=window_start, otp_window_count=window_count)
        return True

    def register_attempt(self, user_id, *, now, max_attempts):
        doc = self.docs.get(user_id)
        if (not doc or not isinstance(doc.get("otp_hash"), str) or not doc.get("otp_expires_at")
                or doc["otp_expires_at"] <= now or doc.get("otp_attempts", 0) >= max_attempts):
            return None
        doc["otp_attempts"] += 1
        return copy.deepcopy(doc)

    def consume_otp(self, user_id, otp_hash):
        doc = self.docs.get(user_id)
        if not doc or doc.get("otp_hash") != otp_hash:
            return False
        self.clear_otp(user_id)
        return True

    def clear_otp(self, user_id):
        for field in ("otp", "otp_hash", "otp_expires_at", "otp_attempts"):
            self.docs[user_id].pop(field, None)


class RecordingSender:
    def __init__(self):
        self.sent = []

    def send(self, to, code, ttl_minutes):
        self.sent.append((to, code, ttl_minutes))
        return True

    def last_code(self):
        return self.sent[-1][1]


class Base(unittest.TestCase):
    env = ENABLED

    def setUp(self):
        app.config["TESTING"] = True
        self.client = app.test_client()
        self.repo = FakeRequestorRepository()
        self.alice = self.repo.add(ALICE)
        self.sender = RecordingSender()
        otp_delivery.use_sender(self.sender)
        service.request_limiter.reset()
        service.verify_limiter.reset()
        self.patches = [
            patch.object(service, "repository", self.repo),
            patch.dict(os.environ, self.env),
            patch("api.requestor.repository.find_by_id", side_effect=self.repo.find_by_id),
            patch("api.auth.repository.find_by_id", return_value=None),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        otp_delivery.use_sender(None)
        service.request_limiter.reset()
        service.verify_limiter.reset()

    def request_code(self, email=ALICE):
        return self.client.post("/api/requestor/login", json={"email": email})

    def verify(self, code, email=ALICE):
        return self.client.post("/api/requestor/verify-otp", json={"email": email, "otp": code})

    def age_last_send(self, user_id, seconds):
        doc = self.repo.docs[user_id]
        doc["otp_sent_at"] -= timedelta(seconds=seconds)


class TestDisabledByDefault(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        service.request_limiter.reset()
        service.verify_limiter.reset()

    def test_off_unless_explicitly_enabled(self):
        sender = RecordingSender()
        otp_delivery.use_sender(sender)
        try:
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop("DOCUCHAIN_REQUESTOR_LOGIN_ENABLED", None)
                c = app.test_client()
                r1 = c.post("/api/requestor/login", json={"email": ALICE})
                r2 = c.post("/api/requestor/verify-otp", json={"email": ALICE, "otp": "123123"})
        finally:
            otp_delivery.use_sender(None)
        self.assertEqual((r1.status_code, r2.status_code), (503, 503))
        self.assertEqual(r1.get_json()["message"], service.UNAVAILABLE_MESSAGE)
        self.assertEqual(sender.sent, [])

    def test_enabled_without_email_sender_stays_unavailable(self):
        env = dict(ENABLED, RESEND_API_KEY="", DOCUCHAIN_OTP_EMAIL_FROM="")
        with patch.dict(os.environ, env):
            r = app.test_client().post("/api/requestor/login", json={"email": ALICE})
        self.assertEqual(r.status_code, 503)

    def test_available_needs_flag_and_both_resend_settings(self):
        full = {"DOCUCHAIN_REQUESTOR_LOGIN_ENABLED": "true", "RESEND_API_KEY": "re_synthetic",
                "DOCUCHAIN_OTP_EMAIL_FROM": "DocuChain <no-reply@docuchain.test>"}
        self.assertTrue(otp_delivery.available(full))
        for missing in full:
            env = dict(full)
            env.pop(missing)
            self.assertFalse(otp_delivery.available(env), missing)
        self.assertFalse(otp_delivery.available(dict(full, DOCUCHAIN_REQUESTOR_LOGIN_ENABLED="1")))


class TestRequestCode(Base):
    def test_registered_and_unknown_addresses_get_the_same_response(self):
        known = self.request_code(ALICE)
        unknown = self.request_code("nobody@docuchain.test")
        self.assertEqual(known.status_code, unknown.status_code)
        self.assertEqual(known.get_json(), unknown.get_json())
        self.assertEqual(known.get_json(), {"message": service.REQUEST_SENT_MESSAGE})
        self.assertNotIn(self.alice, known.get_data(as_text=True))       # no account id

    def test_unknown_address_creates_no_account_and_sends_nothing(self):
        self.request_code("nobody@docuchain.test")
        self.assertEqual(len(self.repo.docs), 1)
        self.assertEqual(self.sender.sent, [])

    def test_inactive_requestor_gets_no_code(self):
        self.repo.docs[self.alice]["is_active"] = False
        r = self.request_code()
        self.assertEqual(r.get_json(), {"message": service.REQUEST_SENT_MESSAGE})
        self.assertEqual(self.sender.sent, [])

    def test_code_is_emailed_and_stored_only_as_a_keyed_hash(self):
        self.request_code()
        to, code, ttl = self.sender.sent[-1]
        self.assertEqual((to, ttl), (ALICE, service.OTP_TTL_MINUTES))
        self.assertRegex(code, r"^\d{6}$")
        doc = self.repo.docs[self.alice]
        self.assertNotIn("otp", doc)
        self.assertNotIn(code, str(doc))
        self.assertEqual(doc["otp_hash"], service.hash_code(self.alice, code))
        self.assertNotEqual(doc["otp_hash"], service.hash_code("f" * 24, code))   # bound to the account
        self.assertEqual(doc["otp_attempts"], 0)

    def test_codes_are_random(self):
        codes = {service.generate_code() for _ in range(300)}
        self.assertTrue(all(re.fullmatch(r"\d{6}", c) for c in codes))
        self.assertGreater(len(codes), 290)
        with patch("api.requestor.service.secrets.randbelow", return_value=42) as rb:
            self.assertEqual(service.generate_code(), "000042")
        rb.assert_called_once_with(1000000)

    def test_email_is_normalized(self):
        self.request_code("Requestor.Alice@DocuChain.TEST")
        self.assertEqual(len(self.sender.sent), 1)

    def test_resend_cooldown(self):
        self.request_code()
        first = self.sender.last_code()
        r = self.request_code()
        self.assertEqual(r.get_json(), {"message": service.REQUEST_SENT_MESSAGE})   # same answer
        self.assertEqual(len(self.sender.sent), 1)                                   # but no new code
        self.age_last_send(self.alice, service.OTP_RESEND_COOLDOWN.total_seconds() + 1)
        self.request_code()
        self.assertEqual(len(self.sender.sent), 2)
        second = self.sender.last_code()
        if second != first:
            self.assertEqual(self.verify(first).status_code, 400)                    # old code replaced
        self.assertEqual(self.verify(second).status_code, 200)

    def test_hourly_cap_per_account(self):
        for _ in range(service.OTP_MAX_SENDS_PER_HOUR + 2):
            self.request_code()
            self.age_last_send(self.alice, service.OTP_RESEND_COOLDOWN.total_seconds() + 1)
        self.assertEqual(len(self.sender.sent), service.OTP_MAX_SENDS_PER_HOUR)
        self.repo.docs[self.alice]["otp_window_start"] -= timedelta(hours=1, seconds=1)
        self.request_code()
        self.assertEqual(len(self.sender.sent), service.OTP_MAX_SENDS_PER_HOUR + 1)

    def test_request_rate_limit_per_client_address(self):
        codes = [self.request_code(f"user{i}@docuchain.test").status_code
                 for i in range(service.request_limiter.limit + 1)]
        self.assertEqual(codes[:-1], [200] * service.request_limiter.limit)
        self.assertEqual(codes[-1], 429)


class TestVerifyCode(Base):
    def code(self):
        self.request_code()
        return self.sender.last_code()

    def test_valid_code_signs_in_once(self):
        code = self.code()
        r = self.verify(code)
        self.assertEqual(r.status_code, 200, r.get_json())
        token = r.get_json()["access_token"]
        with app.app_context():
            claims = decode_token(token)
        self.assertEqual((claims["sub"], claims["role"]), (self.alice, "Requestor"))
        self.assertIn("access_token_cookie", r.headers.get("Set-Cookie", ""))
        self.assertEqual(r.headers.get("Cache-Control"), "no-store")
        me = app.test_client().get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(me.get_json(), {"email": ALICE, "role": "Requestor"})
        self.assertEqual(self.verify(code).status_code, 400)                       # one-time use
        self.assertNotIn("otp_hash", self.repo.docs[self.alice])

    def test_wrong_code_is_generic_and_counted(self):
        code = self.code()
        wrong = f"{(int(code) + 1) % 1000000:06d}"
        r = self.verify(wrong)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()["message"], service.INVALID_CODE_MESSAGE)
        self.assertEqual(self.repo.docs[self.alice]["otp_attempts"], 1)

    def test_five_attempts_then_the_code_is_void(self):
        code = self.code()
        wrong = f"{(int(code) + 1) % 1000000:06d}"
        for _ in range(service.OTP_MAX_ATTEMPTS):
            self.assertEqual(self.verify(wrong).status_code, 400)
        self.assertEqual(self.verify(code).status_code, 400)                       # correct, but too late
        self.assertNotIn("otp_hash", self.repo.docs[self.alice])

    def test_correct_code_on_the_fifth_attempt_still_works(self):
        code = self.code()
        wrong = f"{(int(code) + 1) % 1000000:06d}"
        for _ in range(service.OTP_MAX_ATTEMPTS - 1):
            self.verify(wrong)
        self.assertEqual(self.verify(code).status_code, 200)

    def test_expired_code_is_refused(self):
        code = self.code()
        self.repo.docs[self.alice]["otp_expires_at"] = datetime.now(timezone.utc) - timedelta(seconds=1)
        self.assertEqual(self.verify(code).status_code, 400)

    def test_unknown_address_and_malformed_codes_get_the_same_answer(self):
        code = self.code()
        answers = [self.verify(code, "nobody@docuchain.test"), self.verify("12345"),
                   self.verify("abcdef"), self.verify(""), self.verify(code + "0")]
        for r in answers:
            self.assertEqual(r.status_code, 400)
            self.assertEqual(r.get_json()["message"], service.INVALID_CODE_MESSAGE)
        self.assertEqual(self.verify(code).status_code, 200)    # malformed tries did not burn attempts

    def test_legacy_plain_text_code_is_ignored(self):
        self.repo.docs[self.alice].update(otp="123123",
                                          otp_expires_at=datetime.now(timezone.utc) + timedelta(minutes=5))
        self.assertEqual(self.verify("123123").status_code, 400)

    def test_comparison_is_constant_time(self):
        code = self.code()
        with patch("api.requestor.service.hmac.compare_digest", wraps=hmac.compare_digest) as cd:
            self.verify(code)
        expected = service.hash_code(self.alice, code)
        self.assertIn(unittest.mock.call(expected, expected), cd.call_args_list)

    def test_verify_rate_limit_per_client_address(self):
        statuses = [self.verify("000000", f"user{i}@docuchain.test").status_code
                    for i in range(service.verify_limiter.limit + 1)]
        self.assertEqual(statuses[-1], 429)
        self.assertNotIn(429, statuses[:-1])


class TestAdminCreatesRequestors(Base):
    ADMIN = "a" * 24
    REGISTRAR = "b" * 24

    def setUp(self):
        super().setUp()
        staff = {self.ADMIN: {"_id": self.ADMIN, "email": "admin@docuchain.test", "role": "Admin", "is_active": True},
                 self.REGISTRAR: {"_id": self.REGISTRAR, "email": "registrar@docuchain.test",
                                  "role": "Registrar", "is_active": True}}
        p = patch("api.auth.repository.find_by_id", side_effect=lambda uid: staff.get(str(uid)))
        p.start()
        self.patches.append(p)

    def post(self, who, email):
        with app.app_context():
            token = create_access_token(identity=who)
        return self.client.post("/api/users/requestors", json={"email": email},
                                headers={"Authorization": f"Bearer {token}"})

    def test_admin_creates_a_requestor_that_can_then_sign_in(self):
        r = self.post(self.ADMIN, "New.Requestor@DocuChain.test")
        self.assertEqual(r.status_code, 201, r.get_json())
        self.assertEqual(r.get_json()["email"], "new.requestor@docuchain.test")
        self.request_code("new.requestor@docuchain.test")
        self.assertEqual(self.sender.sent[-1][0], "new.requestor@docuchain.test")

    def test_duplicate_is_409(self):
        self.assertEqual(self.post(self.ADMIN, ALICE).status_code, 409)

    def test_non_admin_and_anonymous_refused(self):
        self.assertEqual(self.post(self.REGISTRAR, "x@docuchain.test").status_code, 403)
        self.assertEqual(self.post(self.alice, "x@docuchain.test").status_code, 403)       # a requestor
        self.assertEqual(self.client.post("/api/users/requestors", json={"email": "x@docuchain.test"}).status_code,
                         401)
        self.assertEqual(len(self.repo.docs), 1)


class TestResendSender(unittest.TestCase):
    KEY = "re_synthetic_key_value"

    def test_request_shape(self):
        captured = {}

        class Resp:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake_urlopen(req, timeout):
            captured.update(url=req.full_url, headers=dict(req.header_items()), body=req.data, timeout=timeout)
            return Resp()

        sender = otp_delivery.ResendSender(self.KEY, "DocuChain <no-reply@docuchain.test>")
        with patch("api.requestor.otp_delivery.urllib.request.urlopen", side_effect=fake_urlopen):
            self.assertTrue(sender.send(ALICE, "482913", 10))
        self.assertEqual(captured["url"], "https://api.resend.com/emails")
        self.assertEqual(captured["headers"]["Authorization"], f"Bearer {self.KEY}")
        self.assertIn(b"482913", captured["body"])
        self.assertIn(ALICE.encode(), captured["body"])
        self.assertLessEqual(captured["timeout"], 10)

    def test_failures_log_no_code_key_or_address(self):
        import urllib.error
        sender = otp_delivery.ResendSender(self.KEY, "DocuChain <no-reply@docuchain.test>")
        err = urllib.error.HTTPError("https://api.resend.com/emails", 422, "bad", {}, None)
        for side_effect in (err, TimeoutError("slow")):
            with patch("api.requestor.otp_delivery.urllib.request.urlopen", side_effect=side_effect), \
                    self.assertLogs("api.requestor.otp_delivery", level="ERROR") as logs:
                self.assertFalse(sender.send(ALICE, "482913", 10))
            text = " ".join(logs.output)
            for secret in ("482913", self.KEY, ALICE):
                self.assertNotIn(secret, text)


TEST_URI = os.getenv("DOCUCHAIN_TEST_MONGO_URI")


@unittest.skipUnless(TEST_URI, "DOCUCHAIN_TEST_MONGO_URI not set (isolated local test database required)")
class TestRequestorRepositoryMongo(unittest.TestCase):
    """The atomic operations of api/requestor/repository.py on a real (local, throwaway) MongoDB."""

    @classmethod
    def setUpClass(cls):
        if TEST_URI == os.getenv("MONGO_URI") or not mongodb.is_local_mongo_uri(TEST_URI):
            raise unittest.SkipTest("refusing: test URI must be local and differ from MONGO_URI")
        from pymongo import MongoClient
        cls.client = MongoClient(TEST_URI, serverSelectionTimeoutMS=3000)
        cls.dbname = f"docuchain_test_{uuid.uuid4().hex[:10]}"
        cls.db = cls.client[cls.dbname]

    @classmethod
    def tearDownClass(cls):
        cls.client.drop_database(cls.dbname)
        cls.client.close()

    def setUp(self):
        from api.requestor import repository
        self.repo = repository
        self.p = patch.object(repository, "db", self.db)
        self.p.start()
        self.user_id = repository.create({"email": f"{uuid.uuid4().hex[:8]}@docuchain.test", "is_active": True,
                                          "otp": "123123"})

    def tearDown(self):
        self.p.stop()

    def issue(self, h="hash-1", minutes=10, previous=None):
        now = datetime.now(timezone.utc)
        return self.repo.issue_otp(self.user_id, previous_sent_at=previous, otp_hash=h,
                                   expires_at=now + timedelta(minutes=minutes), sent_at=now,
                                   window_start=now, window_count=1)

    def test_issue_removes_legacy_code_and_is_optimistic(self):
        self.assertTrue(self.issue())
        doc = self.repo.find_by_id(self.user_id)
        self.assertNotIn("otp", doc)
        self.assertEqual(doc["otp_attempts"], 0)
        self.assertFalse(self.issue("hash-2", previous=None))          # stale read: a concurrent send won
        self.assertTrue(self.issue("hash-2", previous=doc["otp_sent_at"]))

    def test_attempt_limit_expiry_and_single_use(self):
        now = datetime.now(timezone.utc)
        self.issue()
        for n in range(1, 6):
            self.assertEqual(self.repo.register_attempt(self.user_id, now=now, max_attempts=5)["otp_attempts"], n)
        self.assertIsNone(self.repo.register_attempt(self.user_id, now=now, max_attempts=5))
        doc = self.repo.find_by_id(self.user_id)
        self.issue("hash-3", previous=doc["otp_sent_at"])
        self.assertIsNone(self.repo.register_attempt(self.user_id, now=now + timedelta(minutes=11),
                                                     max_attempts=5))
        self.assertTrue(self.repo.consume_otp(self.user_id, "hash-3"))
        self.assertFalse(self.repo.consume_otp(self.user_id, "hash-3"))   # second use refused
        self.assertIsNone(self.repo.register_attempt(self.user_id, now=now, max_attempts=5))

    def test_concurrent_consumption_succeeds_once(self):
        from concurrent.futures import ThreadPoolExecutor
        self.issue("hash-c")
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: self.repo.consume_otp(self.user_id, "hash-c"), range(8)))
        self.assertEqual(results.count(True), 1)


if __name__ == "__main__":
    unittest.main()
