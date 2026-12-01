"""
Fail-closed MongoDB target guard (backend/mongodb.py). Pure checks: no
connection is attempted and no URI is printed. Fictitious hosts only.
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import mongodb  # noqa: E402  (imports safely: MONGO_URI is local or unset in tests)


class TestMongoTargetGuard(unittest.TestCase):
    LOCAL = ["mongodb://localhost:27017", "mongodb://127.0.0.1:27017/docuchain",
             "mongodb://[::1]:27017", "mongodb://user:pw@localhost:27017/?authSource=admin",
             "mongodb://localhost:27017,127.0.0.1:27018/?replicaSet=rs0"]
    REMOTE = ["mongodb+srv://user:pw@cluster0.example.mongodb.net/?appName=x",
              "mongodb://user:pw@db.example.org:27017",
              "mongodb://localhost:27017,db.example.org:27017/?replicaSet=rs0",
              "mongodb://localhost.example.org:27017",
              "mongodb+srv://localhost", "not a uri", ""]

    def test_local_allowed_outside_production(self):
        for uri in self.LOCAL:
            self.assertTrue(mongodb.is_local_mongo_uri(uri), uri)
            mongodb.check_mongo_target(uri, env={})

    def test_remote_refused_outside_production_without_echoing_uri(self):
        for uri in self.REMOTE:
            with self.assertRaises(mongodb.UnsafeMongoTarget) as cm:
                mongodb.check_mongo_target(uri, env={"DOCUCHAIN_ENV": "development"})
            msg = str(cm.exception)
            self.assertNotIn("pw", msg)
            self.assertNotIn("example", msg)

    def test_production_markers_allow_remote(self):
        uri = self.REMOTE[0]
        mongodb.check_mongo_target(uri, env={"RENDER": "true"})
        mongodb.check_mongo_target(uri, env={"DOCUCHAIN_ENV": "production"})
        with self.assertRaises(mongodb.UnsafeMongoTarget):
            mongodb.check_mongo_target(uri, env={"DOCUCHAIN_ENV": "staging"})

    def test_effective_configuration_in_this_test_run_is_local(self):
        self.assertTrue(mongodb.is_local_mongo_uri(mongodb.MONGO_URI))
        self.assertEqual(mongodb.db.name, "docuchaindb-v2")


if __name__ == "__main__":
    unittest.main()
