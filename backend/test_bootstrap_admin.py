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


if __name__ == "__main__":
    unittest.main()
