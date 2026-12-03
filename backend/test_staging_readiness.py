#!/usr/bin/env python3
"""
Regression tests for the staging-readiness changes B, D and E:

  B  hosted deployments refuse a missing / default / short JWT secret, and
     staging also needs its own receipt key and CSRF protection;
  D  staging must name its own (non-production) database; MongoDB timeouts;
  E  logout clears cookies and answers 503 when the revocation store is down,
     other endpoints answer 503 on database errors, and the TTL index is
     verified at startup with bounded retries.

No real secrets: synthetic values only. Mongo tests use a throwaway LOCAL
database (DOCUCHAIN_TEST_MONGO_URI).
"""

import os
import sys
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

from pymongo.errors import ServerSelectionTimeoutError  # noqa: E402
from werkzeug.security import generate_password_hash  # noqa: E402

import mongodb  # noqa: E402
import startup_checks  # noqa: E402
from api.auth import revocation  # noqa: E402
from api.records import receipt  # noqa: E402
from app import app  # noqa: E402

GOOD_JWT = "j" * 48
GOOD_RECEIPT = "r" * 48
REMOTE = "mongodb+srv://<user>:<password>@cluster0.example.mongodb.net/"


class TestHostedSecrets(unittest.TestCase):
    def problems(self, **env):
        return startup_checks.secret_problems(env)

    def test_development_is_not_checked(self):
        self.assertEqual(self.problems(), [])
        self.assertEqual(self.problems(DOCUCHAIN_ENV="development", JWT_SECRET_KEY=""), [])

    def test_production_refuses_missing_default_and_short_jwt_secret(self):
        for env in ({"RENDER": "true"}, {"DOCUCHAIN_ENV": "production"}):
            self.assertIn("JWT_SECRET_KEY is not set", self.problems(**env))
            self.assertIn("JWT_SECRET_KEY is the development default",
                          self.problems(**env, **{"JWT_SECRET_KEY": startup_checks.DEV_DEFAULT_JWT_SECRET}))
            self.assertTrue(any("shorter" in p for p in self.problems(**env, JWT_SECRET_KEY="short")))
            self.assertEqual(self.problems(**env, **{"JWT_SECRET_KEY": GOOD_JWT}), [])

    def test_default_secret_constant_matches_config_and_receipt(self):
        import config
        self.assertEqual(startup_checks.DEV_DEFAULT_JWT_SECRET, receipt.DEV_DEFAULT_SECRET)
        src = Path(config.__file__).read_text(encoding="utf-8")
        self.assertIn(startup_checks.DEV_DEFAULT_JWT_SECRET, src)

    def test_staging_needs_receipt_key_and_csrf(self):
        base = {"DOCUCHAIN_ENV": "staging", "RENDER": "true", "JWT_SECRET_KEY": GOOD_JWT}
        self.assertIn("DOCUCHAIN_RECEIPT_KEY is not set", self.problems(**base))
        self.assertTrue(any("shorter" in p for p in self.problems(**base, DOCUCHAIN_RECEIPT_KEY="x")))
        self.assertIn("DOCUCHAIN_RECEIPT_KEY must differ from JWT_SECRET_KEY",
                      self.problems(**base, **{"DOCUCHAIN_RECEIPT_KEY": GOOD_JWT}))
        self.assertIn("JWT_COOKIE_CSRF_PROTECT must stay true",
                      self.problems(**base, **{"DOCUCHAIN_RECEIPT_KEY": GOOD_RECEIPT}, JWT_COOKIE_CSRF_PROTECT="false"))
        self.assertEqual(self.problems(**base, **{"DOCUCHAIN_RECEIPT_KEY": GOOD_RECEIPT}), [])

    def test_refusal_names_settings_but_never_values(self):
        secret = "s" * 10
        with self.assertRaises(startup_checks.UnsafeConfiguration) as cm:
            startup_checks.check_hosted_secrets({"DOCUCHAIN_ENV": "staging", "JWT_SECRET_KEY": secret,
                                                 "DOCUCHAIN_RECEIPT_KEY": secret})
        self.assertIn("JWT_SECRET_KEY", str(cm.exception))
        self.assertNotIn(secret, str(cm.exception))

    def test_receipts_refuse_the_default_secret_on_staging(self):
        with patch.dict(os.environ, {"DOCUCHAIN_ENV": "staging"}), \
                patch("config.Config.JWT_SECRET_KEY", receipt.DEV_DEFAULT_SECRET):
            os.environ.pop("DOCUCHAIN_RECEIPT_KEY", None)
            self.assertFalse(receipt.key_status()["ok"])


class TestStagingDatabase(unittest.TestCase):
    def test_environment_precedence(self):
        self.assertEqual(mongodb.deployment_environment({}), "development")
        self.assertEqual(mongodb.deployment_environment({"RENDER": "true"}), "production")
        self.assertEqual(mongodb.deployment_environment({"DOCUCHAIN_ENV": "Production"}), "production")
        self.assertEqual(mongodb.deployment_environment({"DOCUCHAIN_ENV": "staging", "RENDER": "true"}), "staging")
        self.assertFalse(mongodb.is_production_environment({"DOCUCHAIN_ENV": "staging", "RENDER": "true"}))

    def test_staging_requires_its_own_database_name(self):
        staging = {"DOCUCHAIN_ENV": "staging", "RENDER": "true"}
        for name in ("", "docuchaindb-v2", "DocuchainDB-V2"):
            with self.assertRaises(mongodb.UnsafeMongoTarget):
                mongodb.database_name(dict(staging, DOCUCHAIN_DB_NAME=name))
            with self.assertRaises(mongodb.UnsafeMongoTarget):
                mongodb.check_mongo_target(REMOTE, dict(staging, DOCUCHAIN_DB_NAME=name))
        env = dict(staging, DOCUCHAIN_DB_NAME="docuchain-staging")
        self.assertEqual(mongodb.database_name(env), "docuchain-staging")
        mongodb.check_mongo_target(REMOTE, env)            # remote staging cluster allowed

    def test_development_still_local_only_and_default_name_unchanged(self):
        with self.assertRaises(mongodb.UnsafeMongoTarget):
            mongodb.check_mongo_target(REMOTE, {"DOCUCHAIN_DB_NAME": "docuchain-staging"})
        self.assertEqual(mongodb.database_name({}), "docuchaindb-v2")
        self.assertEqual(mongodb.database_name({"RENDER": "true"}), "docuchaindb-v2")

    def test_invalid_database_names_refused_without_echo(self):
        for name in ("a/b", "a.b", "a b", "x" * 64, "$admin"):
            with self.assertRaises(mongodb.UnsafeMongoTarget) as cm:
                mongodb.database_name({"DOCUCHAIN_DB_NAME": name})
            self.assertNotIn(name, str(cm.exception))

    def test_client_timeouts(self):
        self.assertEqual(mongodb.client_timeout_ms({}), 5000)
        self.assertEqual(mongodb.client_timeout_ms({"DOCUCHAIN_MONGO_TIMEOUT_MS": "100"}), 500)
        self.assertEqual(mongodb.client_timeout_ms({"DOCUCHAIN_MONGO_TIMEOUT_MS": "999999"}), 30000)
        self.assertEqual(mongodb.client_timeout_ms({"DOCUCHAIN_MONGO_TIMEOUT_MS": "abc"}), 5000)
        self.assertLessEqual(mongodb.client.options.server_selection_timeout, 30)


class _Down:
    """Revocation store whose database is unreachable."""

    def is_revoked(self, jti):
        raise ServerSelectionTimeoutError("synthetic-driver-detail")

    def revoke(self, *a, **k):
        raise ServerSelectionTimeoutError("synthetic-driver-detail")


class _ReadOnlyUp(_Down):
    def is_revoked(self, jti):
        return False


class TestDatabaseUnavailable(unittest.TestCase):
    REGISTRAR = "b" * 24
    PASSWORD = "synthetic-test-password-123"

    def setUp(self):
        app.config["TESTING"] = True
        user = {"_id": self.REGISTRAR, "email": "registrar@docuchain.test", "role": "Registrar",
                "is_active": True, "password": generate_password_hash(self.PASSWORD)}
        self.patches = [
            patch("api.auth.repository.get_by_email", return_value=user),
            patch("api.auth.repository.find_by_id", return_value=user),
        ]
        for p in self.patches:
            p.start()
        client = app.test_client()
        r = client.post("/api/auth/login", json={"email": user["email"], "password": self.PASSWORD})
        self.token = r.get_json()["access_token"]

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def logout(self, store):
        revocation.use_store(store)
        return app.test_client().post("/api/auth/logout", headers={"Authorization": f"Bearer {self.token}"})

    def assert_cookies_cleared(self, r):
        cookies = " ".join(r.headers.getlist("Set-Cookie"))
        self.assertIn("access_token_cookie=;", cookies)
        self.assertIn("csrf_access_token=;", cookies)

    def test_logout_when_the_check_fails_clears_cookies_and_returns_503(self):
        r = self.logout(_Down())
        self.assertEqual(r.status_code, 503)
        self.assert_cookies_cleared(r)
        self.assertNotIn("synthetic-driver-detail", r.get_data(as_text=True))
        self.assertEqual(r.headers.get("Cache-Control"), "no-store")

    def test_logout_when_the_write_fails_clears_cookies_and_returns_503(self):
        r = self.logout(_ReadOnlyUp())
        self.assertEqual(r.status_code, 503)
        self.assert_cookies_cleared(r)

    def test_protected_endpoint_answers_503_not_500(self):
        revocation.use_store(_Down())
        r = app.test_client().get("/api/auth/me", headers={"Authorization": f"Bearer {self.token}"})
        self.assertEqual(r.status_code, 503)
        self.assertNotIn("synthetic-driver-detail", r.get_data(as_text=True))

    def test_logout_still_200_when_the_store_works(self):
        self.assertEqual(self.logout(revocation.MemoryRevocationStore()).status_code, 200)


class TestIndexRetryBackoff(unittest.TestCase):
    def test_failed_index_creation_is_not_retried_on_every_request(self):
        calls = []

        class Col:
            def create_index(self, *a, **k):
                calls.append(1)
                raise ServerSelectionTimeoutError("down")

            def find_one(self, *a, **k):
                return None

        class Db(dict):
            def __getitem__(self, name):
                return Col()

        store = revocation.MongoRevocationStore(Db())
        with self.assertLogs("api.auth.revocation", level="ERROR"):
            for _ in range(5):
                store.is_revoked("some-jti")
        self.assertEqual(len(calls), 1)

    def test_conflicting_index_is_reported_clearly(self):
        from pymongo.errors import OperationFailure

        class Col:
            def create_index(self, *a, **k):
                raise OperationFailure("conflict", code=85)

        store = revocation.MongoRevocationStore()
        with self.assertLogs("api.auth.revocation", level="ERROR") as logs:
            self.assertFalse(store.ensure_indexes(Col()))
        self.assertIn("already exists with other options", " ".join(logs.output))

    def test_startup_check_never_raises(self):
        class Broken:
            def verify_ttl_index(self):
                raise ServerSelectionTimeoutError("down")
        with self.assertLogs("api.auth.revocation", level="ERROR"):
            self.assertFalse(revocation.startup_check(Broken()))
        self.assertTrue(revocation.startup_check(revocation.MemoryRevocationStore()))


TEST_URI = os.getenv("DOCUCHAIN_TEST_MONGO_URI")


@unittest.skipUnless(TEST_URI, "DOCUCHAIN_TEST_MONGO_URI not set (isolated local test database required)")
class TestTtlIndexStartupMongo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if TEST_URI == os.getenv("MONGO_URI") or not mongodb.is_local_mongo_uri(TEST_URI):
            raise unittest.SkipTest("refusing: test URI must be local and differ from MONGO_URI")
        from pymongo import MongoClient
        cls.client = MongoClient(TEST_URI, serverSelectionTimeoutMS=3000)

    @classmethod
    def tearDownClass(cls):
        cls.client.close()

    def setUp(self):
        self.dbname = f"docuchain_test_{uuid.uuid4().hex[:10]}"
        self.db = self.client[self.dbname]

    def tearDown(self):
        self.client.drop_database(self.dbname)

    def test_startup_check_creates_and_verifies_the_index(self):
        self.assertTrue(revocation.startup_check(revocation.MongoRevocationStore(self.db)))
        info = self.db[revocation.COLLECTION].index_information()
        self.assertEqual(info[revocation.TTL_INDEX]["expireAfterSeconds"], 0)

    def test_startup_check_detects_a_non_ttl_index(self):
        self.db[revocation.COLLECTION].create_index([("expires_at", 1)], name="manual")
        with self.assertLogs("api.auth.revocation", level="ERROR"):
            self.assertFalse(revocation.startup_check(revocation.MongoRevocationStore(self.db)))


if __name__ == "__main__":
    unittest.main()
