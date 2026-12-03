"""
bootstrap_admin.py tests. Refusal paths need no database. Creation paths run
against a THROW-AWAY database on the local test server named by
DOCUCHAIN_TEST_MONGO_URI (skipped otherwise); the app's `db` handles are
pointed at it, so docuchaindb-v2 is never touched. Fictitious data only.
"""

import io
import os
import subprocess
import sys
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND))

import bootstrap_admin  # noqa: E402

TEST_URI = os.getenv("DOCUCHAIN_TEST_MONGO_URI")
GOOD = "Correct-Horse-Battery-9"


class TestRefusalsWithoutDatabase(unittest.TestCase):
    def test_refuses_in_production(self):
        for env in ({"RENDER": "true"}, {"DOCUCHAIN_ENV": "production"}):
            out = io.StringIO()
            rc = bootstrap_admin.main(["--email", "a@school.test", "--password-stdin"],
                                      stdin=io.StringIO(GOOD + "\n"), env=env, out=out)
            self.assertEqual(rc, 2)
            self.assertIn("production", out.getvalue())

    def test_refuses_remote_mongo_target_in_fresh_process(self):
        env = dict(os.environ, MONGO_URI="mongodb+srv://user:pw@cluster0.example.mongodb.net/",
                   PYTHONDONTWRITEBYTECODE="1")
        env.pop("RENDER", None)
        env.pop("DOCUCHAIN_ENV", None)
        r = subprocess.run([sys.executable, "bootstrap_admin.py", "--email", "a@school.test", "--password-stdin"],
                           cwd=str(BACKEND), env=env, input=GOOD + "\n", capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("UnsafeMongoTarget", r.stdout)
        self.assertNotIn("pw@", r.stdout + r.stderr)

    def test_password_cannot_be_given_as_an_argument(self):
        with self.assertRaises(SystemExit):
            bootstrap_admin.main(["--email", "a@school.test", "--password", GOOD], env={}, out=io.StringIO())

    def test_password_rules(self):
        self.assertIsNotNone(bootstrap_admin._password_problem("short", "a@b.test"))
        self.assertIsNotNone(bootstrap_admin._password_problem("aaaaaaaaaaaaaa", "a@b.test"))
        self.assertIsNotNone(bootstrap_admin._password_problem("a@b.test.long1", "a@b.test.long1"))
        self.assertIsNone(bootstrap_admin._password_problem(GOOD, "a@b.test"))


@unittest.skipUnless(TEST_URI, "DOCUCHAIN_TEST_MONGO_URI not set (isolated test database required)")
class TestBootstrapOnThrowawayDatabase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import mongodb
        from pymongo import MongoClient
        if TEST_URI == os.getenv("MONGO_URI") or not mongodb.is_local_mongo_uri(TEST_URI):
            raise unittest.SkipTest("test URI must be a separate local server string")
        cls.client = MongoClient(TEST_URI, serverSelectionTimeoutMS=2000)
        cls.client.admin.command("ping")
        cls.dbname = f"docuchain_test_{uuid.uuid4().hex[:10]}"
        cls.db = cls.client[cls.dbname]

    @classmethod
    def tearDownClass(cls):
        cls.client.drop_database(cls.dbname)
        cls.client.close()

    def setUp(self):
        self.db.users.delete_many({})
        self.db.security_events.delete_many({})
        self.patches = [patch("mongodb.db", self.db), patch("api.users.repository.db", self.db)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def run_main(self, email, password_line):
        out = io.StringIO()
        rc = bootstrap_admin.main(["--email", email, "--password-stdin"],
                                  stdin=io.StringIO(password_line), env={}, out=out)
        return rc, out.getvalue()

    def test_creates_admin_with_app_logic_and_records_event(self):
        from werkzeug.security import check_password_hash
        rc, out = self.run_main("First.Admin@School.test", GOOD + "\n")
        self.assertEqual(rc, 0, out)
        self.assertNotIn(GOOD, out, "password never printed")
        u = self.db.users.find_one({"email": "first.admin@school.test"})
        self.assertEqual((u["role"], u["is_active"]), ("Admin", True))
        self.assertNotEqual(u["password"], GOOD)
        self.assertTrue(check_password_hash(u["password"], GOOD))
        ev = list(self.db.security_events.find({"type": "admin_bootstrapped"}))
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]["user_id"], str(u["_id"]))
        self.assertEqual(ev[0]["mongo_target"], "local")
        self.assertNotIn("password", ev[0])

    def test_refuses_when_an_admin_exists(self):
        self.assertEqual(self.run_main("one@school.test", GOOD + "\n")[0], 0)
        rc, out = self.run_main("two@school.test", GOOD + "\n")
        self.assertEqual(rc, 3)
        self.assertIn("already exists", out)
        self.assertEqual(self.db.users.count_documents({"role": "Admin"}), 1)
        self.assertEqual(self.db.security_events.count_documents({}), 1)

    def test_refuses_weak_or_missing_password_and_bad_email(self):
        for email, pw in (("a@school.test", "short\n"), ("a@school.test", ""), ("not-an-email", GOOD + "\n")):
            rc, out = self.run_main(email, pw)
            self.assertEqual(rc, 4, out)
        self.assertEqual(self.db.users.count_documents({}), 0)
        self.assertEqual(self.db.security_events.count_documents({}), 0)


STAGING_ENV = {"DOCUCHAIN_ENV": "staging", "DOCUCHAIN_DB_NAME": "docuchain-staging"}


class TestStagingRefusalsWithoutDatabase(unittest.TestCase):
    def run_main(self, env, *extra):
        out = io.StringIO()
        rc = bootstrap_admin.main(["--email", "a@school.test", "--password-stdin", *extra],
                                  stdin=io.StringIO(GOOD + "\n"), env=env, out=out)
        return rc, out.getvalue()

    def test_staging_settings_are_strict(self):
        cases = [
            ({}, "DOCUCHAIN_ENV=staging"),
            ({"DOCUCHAIN_ENV": "development", "DOCUCHAIN_DB_NAME": "docuchain-staging"}, "DOCUCHAIN_ENV=staging"),
            ({"DOCUCHAIN_ENV": "staging"}, "DOCUCHAIN_DB_NAME"),
            ({"DOCUCHAIN_ENV": "staging", "DOCUCHAIN_DB_NAME": "docuchaindb-v2"}, "production database name"),
            ({"DOCUCHAIN_ENV": "staging", "DOCUCHAIN_DB_NAME": "docuchain-test"}, "must contain 'staging'"),
        ]
        for env, expected in cases:
            rc, out = self.run_main(env, "--staging", "--confirm-database", env.get("DOCUCHAIN_DB_NAME", ""))
            self.assertEqual(rc, 2, (env, out))
            self.assertIn(expected, out)

    def test_confirmation_must_match(self):
        rc, out = self.run_main(STAGING_ENV, "--staging", "--confirm-database", "docuchain-stagin")
        self.assertEqual(rc, 2)
        self.assertIn("--confirm-database", out)

    def test_production_and_render_still_refused_with_staging_flag(self):
        for env in (dict(STAGING_ENV, RENDER="true"), dict(STAGING_ENV, DOCUCHAIN_ENV="production")):
            rc, out = self.run_main(env, "--staging", "--confirm-database", "docuchain-staging")
            self.assertEqual(rc, 2)
            self.assertIn("production", out)

    def test_staging_env_without_flag_refused(self):
        rc, out = self.run_main(STAGING_ENV)
        self.assertEqual(rc, 2)
        self.assertIn("requires --staging", out)

    def test_tls_detection(self):
        self.assertTrue(bootstrap_admin._uses_tls("mongodb+srv://h.example.net/"))
        self.assertTrue(bootstrap_admin._uses_tls("mongodb://h.example.net:27017/?tls=true"))
        self.assertFalse(bootstrap_admin._uses_tls("mongodb://h.example.net:27017/"))

    def test_remote_staging_without_tls_refused_in_fresh_process(self):
        env = dict(os.environ, MONGO_URI="mongodb://<user>:<password>@db.example.org:27017/",
                   PYTHONDONTWRITEBYTECODE="1", **STAGING_ENV)
        env.pop("RENDER", None)
        r = subprocess.run([sys.executable, "bootstrap_admin.py", "--email", "a@school.test", "--password-stdin",
                            "--staging", "--confirm-database", "docuchain-staging"],
                           cwd=str(BACKEND), env=env, input=GOOD + "\n", capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("must use TLS", r.stdout)
        self.assertNotIn("db.example.org", r.stdout + r.stderr)


@unittest.skipUnless(TEST_URI, "DOCUCHAIN_TEST_MONGO_URI not set (isolated test database required)")
class TestStagingBootstrapOnThrowawayDatabase(unittest.TestCase):
    """Local throwaway database standing in for the staging database (staging allows a local URI)."""

    @classmethod
    def setUpClass(cls):
        import mongodb
        from pymongo import MongoClient
        if TEST_URI == os.getenv("MONGO_URI") or not mongodb.is_local_mongo_uri(TEST_URI):
            raise unittest.SkipTest("test URI must be a separate local server string")
        cls.client = MongoClient(TEST_URI, serverSelectionTimeoutMS=2000)
        cls.dbname = f"docuchain_staging_test_{uuid.uuid4().hex[:8]}"
        cls.db = cls.client[cls.dbname]

    @classmethod
    def tearDownClass(cls):
        cls.client.drop_database(cls.dbname)
        cls.client.close()

    def setUp(self):
        for c in self.db.list_collection_names():
            self.db.drop_collection(c)
        self.env = {"DOCUCHAIN_ENV": "staging", "DOCUCHAIN_DB_NAME": self.dbname}
        self.patches = [patch("mongodb.db", self.db), patch("api.users.repository.db", self.db)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def run_main(self, visible=("admin",)):
        out = io.StringIO()
        with patch.object(type(self.db.client), "list_database_names", return_value=list(visible)):
            rc = bootstrap_admin.main(["--email", "staging.admin@school.test", "--password-stdin", "--staging",
                                       "--confirm-database", self.dbname],
                                      stdin=io.StringIO(GOOD + "\n"), env=self.env, out=out)
        return rc, out.getvalue()

    def test_creates_admin_marks_database_and_records_event(self):
        rc, out = self.run_main()
        self.assertEqual(rc, 0, out)
        self.assertNotIn(GOOD, out)
        self.assertEqual(self.db.users.count_documents({"role": "Admin"}), 1)
        self.assertEqual(self.db.deployment_marker.find_one({"_id": "environment"})["value"], "staging")
        ev = self.db.security_events.find_one({"type": "admin_bootstrapped"})
        self.assertEqual((ev["mongo_target"], ev["database"]), ("staging", self.dbname))

    def test_refused_when_production_database_is_visible(self):
        rc, out = self.run_main(visible=("admin", "docuchaindb-v2", self.dbname))
        self.assertEqual(rc, 2)
        self.assertIn("can see the production database", out)
        self.assertEqual(self.db.users.count_documents({}), 0)

    def test_refused_for_a_non_empty_unmarked_database(self):
        self.db.form137_records.insert_one({"synthetic": True})
        rc, out = self.run_main()
        self.assertEqual(rc, 2)
        self.assertIn("not empty and has no staging marker", out)
        self.assertEqual(self.db.users.count_documents({}), 0)

    def test_refused_for_a_database_marked_otherwise(self):
        self.db.deployment_marker.insert_one({"_id": "environment", "value": "production"})
        rc, out = self.run_main()
        self.assertEqual(rc, 2)
        self.assertIn("non-staging", out)

    def test_refused_when_connected_database_differs_from_setting(self):
        self.env["DOCUCHAIN_DB_NAME"] = "other-staging"
        out = io.StringIO()
        rc = bootstrap_admin.main(["--email", "a@school.test", "--password-stdin", "--staging",
                                   "--confirm-database", "other-staging"],
                                  stdin=io.StringIO(GOOD + "\n"), env=self.env, out=out)
        self.assertEqual(rc, 2)
        self.assertIn("not DOCUCHAIN_DB_NAME", out.getvalue())


if __name__ == "__main__":
    unittest.main()
