#!/usr/bin/env python3
"""
Regression tests: logout revokes the session server-side (local smoke test
2026-12-03, issue 2). Before the fix logout only cleared cookies, and the
token the frontend keeps in localStorage stayed valid until expiry.

Unit tests use the real login / logout routes with a patched user lookup and
the in-memory revocation store that conftest.py installs per test.
TestMongoRevocationStore runs only when DOCUCHAIN_TEST_MONGO_URI points at a
LOCAL test server; it uses a throwaway database that it drops afterwards.
Synthetic identities and passwords only.
"""

import os
import sys
import time
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

from flask_jwt_extended import decode_token  # noqa: E402
from werkzeug.security import generate_password_hash  # noqa: E402

import mongodb  # noqa: E402
from api.auth import revocation  # noqa: E402
from app import app  # noqa: E402

PASSWORD = "synthetic-test-password-123"
REGISTRAR = "b" * 24
USER = {"_id": REGISTRAR, "email": "registrar@docuchain.test", "role": "Registrar", "is_active": True,
        "password": generate_password_hash(PASSWORD)}
ACCESS_COOKIE = "access_token_cookie"
CSRF_COOKIE = "csrf_access_token"


class Base(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        self.store = revocation.get_store()
        self.assertIsInstance(self.store, revocation.MemoryRevocationStore)   # conftest fixture
        by_email = {USER["email"]: USER}
        self.patches = [
            patch("api.auth.repository.get_by_email", side_effect=lambda e: by_email.get(e)),
            patch("api.auth.repository.find_by_id", side_effect=lambda uid: USER if str(uid) == REGISTRAR else None),
            patch("api.requestor.repository.find_by_id", return_value=None),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def login(self, client=None):
        client = client or app.test_client()
        r = client.post("/api/auth/login", json={"email": USER["email"], "password": PASSWORD})
        self.assertEqual(r.status_code, 200, r.get_json())
        return client, r.get_json()["access_token"], r

    @staticmethod
    def bearer(token):
        return {"Authorization": f"Bearer {token}"}

    def me_with_bearer_only(self, token):
        # A fresh client has no cookies: the token is supplied manually.
        return app.test_client().get("/api/auth/me", headers=self.bearer(token))

    @staticmethod
    def jti(token):
        with app.app_context():
            return decode_token(token)["jti"]


class TestLogoutRevokesSession(Base):
    def test_bearer_logout_revokes_the_token(self):
        _, token, _ = self.login()
        self.assertEqual(self.me_with_bearer_only(token).status_code, 200)
        r = app.test_client().post("/api/auth/logout", headers=self.bearer(token))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.me_with_bearer_only(token).status_code, 401)
        self.assertTrue(self.store.is_revoked(self.jti(token)))

    def test_frontend_style_logout_header_and_cookie(self):
        # The SPA sends the Bearer header and the cookie together.
        client, token, _ = self.login()
        r = client.post("/api/auth/logout", headers=self.bearer(token))
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(client.get_cookie(ACCESS_COOKIE))          # cookies cleared
        self.assertEqual(self.me_with_bearer_only(token).status_code, 401)

    def test_revoked_token_refused_when_replayed_as_a_cookie(self):
        client, token, _ = self.login()
        app.test_client().post("/api/auth/logout", headers=self.bearer(token))   # logged out elsewhere
        # The original browser still holds the cookie: it must not work any more.
        self.assertEqual(client.get("/api/auth/me").status_code, 401)

    def test_cookie_session_logout_with_csrf_header_revokes(self):
        client, token, _ = self.login()
        csrf = client.get_cookie(CSRF_COOKIE).value
        r = client.post("/api/auth/logout", headers={"X-CSRF-TOKEN": csrf})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.me_with_bearer_only(token).status_code, 401)

    def test_revoked_token_refused_on_protected_role_routes(self):
        _, token, _ = self.login()
        app.test_client().post("/api/auth/logout", headers=self.bearer(token))
        c = app.test_client()
        self.assertEqual(c.get("/api/form137/records", headers=self.bearer(token)).status_code, 401)
        self.assertEqual(c.get("/api/users", headers=self.bearer(token)).status_code, 401)

    def test_logout_without_a_token_is_idempotent_and_revokes_nothing(self):
        r = app.test_client().post("/api/auth/logout")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.store.entries, {})
        self.assertIn(ACCESS_COOKIE, " ".join(r.headers.getlist("Set-Cookie")))   # still cleared

    def test_second_logout_with_revoked_token_is_harmless(self):
        _, token, _ = self.login()
        c = app.test_client()
        self.assertEqual(c.post("/api/auth/logout", headers=self.bearer(token)).status_code, 200)
        self.assertEqual(c.post("/api/auth/logout", headers=self.bearer(token)).status_code, 200)
        self.assertEqual(len(self.store.entries), 1)

    def test_garbage_token_at_logout_is_not_an_error(self):
        r = app.test_client().post("/api/auth/logout", headers=self.bearer("not.a.jwt"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.store.entries, {})


class TestSessions(Base):
    def test_per_session_revocation_keeps_other_sessions(self):
        _, t1, _ = self.login()
        _, t2, _ = self.login()
        self.assertNotEqual(self.jti(t1), self.jti(t2))
        app.test_client().post("/api/auth/logout", headers=self.bearer(t1))
        self.assertEqual(self.me_with_bearer_only(t1).status_code, 401)
        self.assertEqual(self.me_with_bearer_only(t2).status_code, 200)

    def test_fresh_login_after_logout_works(self):
        _, old, _ = self.login()
        app.test_client().post("/api/auth/logout", headers=self.bearer(old))
        _, new, _ = self.login()
        self.assertEqual(self.me_with_bearer_only(new).status_code, 200)
        self.assertEqual(self.me_with_bearer_only(old).status_code, 401)

    def test_session_persists_across_requests_until_logout(self):
        client, token, _ = self.login()
        for _ in range(3):
            self.assertEqual(client.get("/api/auth/me").status_code, 200)               # cookie
            self.assertEqual(self.me_with_bearer_only(token).status_code, 200)          # header

    def test_revocation_entry_expires_with_the_token_and_stores_no_token(self):
        _, token, _ = self.login()
        app.test_client().post("/api/auth/logout", headers=self.bearer(token))
        with app.app_context():
            payload = decode_token(token, allow_expired=True)
        entry = self.store.entries[payload["jti"]]
        self.assertEqual(entry["expires_at"], datetime.fromtimestamp(payload["exp"], tz=timezone.utc))
        self.assertEqual(entry["user_id"], REGISTRAR)
        self.assertNotIn(token, repr(entry))


class TestCookieProtectionsPreserved(Base):
    def test_login_cookie_attributes_unchanged(self):
        _, _, r = self.login()
        cookies = {c.split("=", 1)[0]: c.lower() for c in r.headers.getlist("Set-Cookie")}
        self.assertIn("httponly", cookies[ACCESS_COOKIE])
        self.assertNotIn("httponly", cookies[CSRF_COOKIE])
        self.assertIn(f"samesite={app.config['JWT_COOKIE_SAMESITE'].lower()}", cookies[ACCESS_COOKIE])
        self.assertEqual("secure" in cookies[ACCESS_COOKIE], bool(app.config["JWT_COOKIE_SECURE"]))
        self.assertTrue(app.config["JWT_COOKIE_CSRF_PROTECT"])

    def test_cookie_post_without_csrf_header_still_refused(self):
        client, _, _ = self.login()
        r = client.post("/api/form137/records", json={"client_request_id": "csrfprobe1"})
        self.assertEqual(r.status_code, 401)

    def test_cookie_logout_without_csrf_does_not_revoke(self):
        # Without the CSRF header the cookie does not authenticate the logout:
        # cookies are cleared, but no cross-site request can revoke a session.
        client, token, _ = self.login()
        r = client.post("/api/auth/logout")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.store.entries, {})
        self.assertIsNone(client.get_cookie(ACCESS_COOKIE))


class TestFailClosed(Base):
    def test_token_without_jti_is_treated_as_revoked(self):
        self.assertTrue(revocation.is_revoked({}, {"sub": REGISTRAR, "type": "access"}))

    def test_store_failure_does_not_let_the_token_through(self):
        _, token, _ = self.login()

        class Broken:
            def is_revoked(self, jti):
                raise RuntimeError("database unavailable")

        revocation.use_store(Broken())
        r = self.me_with_bearer_only(token)
        self.assertNotEqual(r.status_code, 200)
        self.assertNotIn("database unavailable", r.get_data(as_text=True))

    def test_default_store_is_mongodb(self):
        revocation.use_store(None)
        self.assertIsInstance(revocation.get_store(), revocation.MongoRevocationStore)

    def test_payload_without_exp_gets_a_bounded_expiry(self):
        revocation.revoke_payload({"jti": "j-no-exp", "sub": REGISTRAR, "type": "access"})
        exp = self.store.entries["j-no-exp"]["expires_at"]
        self.assertLessEqual(exp, datetime.now(timezone.utc) + revocation.FALLBACK_LIFETIME)


TEST_URI = os.getenv("DOCUCHAIN_TEST_MONGO_URI")


@unittest.skipUnless(TEST_URI, "DOCUCHAIN_TEST_MONGO_URI not set (isolated local test database required)")
class TestMongoRevocationStore(Base):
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
        super().setUp()
        self.mstore = revocation.MongoRevocationStore(self.db)
        revocation.use_store(self.mstore)

    def test_ttl_index_on_token_expiry(self):
        self.mstore.ensure_indexes()
        ix = {i["name"]: i for i in self.db[revocation.COLLECTION].list_indexes()}
        self.assertIn(revocation.TTL_INDEX, ix)
        self.assertEqual(dict(ix[revocation.TTL_INDEX]["key"]), {"expires_at": 1})
        self.assertEqual(ix[revocation.TTL_INDEX]["expireAfterSeconds"], 0)

    def test_full_flow_against_mongodb(self):
        _, t1, _ = self.login()
        _, t2, _ = self.login()
        app.test_client().post("/api/auth/logout", headers=self.bearer(t1))
        self.assertEqual(self.me_with_bearer_only(t1).status_code, 401)
        self.assertEqual(self.me_with_bearer_only(t2).status_code, 200)
        doc = self.db[revocation.COLLECTION].find_one({"_id": self.jti(t1)})
        self.assertIsNotNone(doc)
        self.assertEqual(set(doc), {"_id", "user_id", "token_type", "revoked_at", "expires_at"})
        with app.app_context():
            exp = decode_token(t1)["exp"]
        self.assertEqual(doc["expires_at"].replace(tzinfo=timezone.utc),
                         datetime.fromtimestamp(exp, tz=timezone.utc))

    def test_revoke_is_idempotent(self):
        p = {"jti": "j-" + uuid.uuid4().hex, "sub": REGISTRAR, "type": "access",
             "exp": int(time.time()) + 3600}
        revocation.revoke_payload(p)
        revocation.revoke_payload(p)
        self.assertEqual(self.db[revocation.COLLECTION].count_documents({"_id": p["jti"]}), 1)

    def test_expired_entries_are_removed_by_mongodb(self):
        # The TTL monitor runs about every 60 s; poll for up to 150 s.
        self.mstore.ensure_indexes()
        jti = "j-expired-" + uuid.uuid4().hex
        self.mstore.revoke(jti, user_id=REGISTRAR, token_type="access",
                           expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
                           revoked_at=datetime.now(timezone.utc) - timedelta(minutes=2))
        col = self.db[revocation.COLLECTION]
        self.assertEqual(col.count_documents({"_id": jti}), 1)
        deadline = time.time() + 150
        while time.time() < deadline and col.count_documents({"_id": jti}):
            time.sleep(5)
        self.assertEqual(col.count_documents({"_id": jti}), 0, "TTL index did not remove the expired entry")


if __name__ == "__main__":
    unittest.main()
