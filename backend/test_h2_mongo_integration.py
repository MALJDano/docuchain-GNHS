"""
H2 MongoDB integration test for the verified-record repository - ISOLATED.

Runs ONLY when DOCUCHAIN_TEST_MONGO_URI is set. It never uses MONGO_URI (the
application database), creates a throw-away database named
docuchain_test_<random>, uses synthetic records only, and drops that database
afterwards. Skipped otherwise.

    DOCUCHAIN_TEST_MONGO_URI=mongodb://localhost:27017 python -m pytest backend/test_h2_mongo_integration.py
"""

import os
import sys
import threading
import unittest
import uuid
from datetime import datetime, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND_DIR))

TEST_URI = os.getenv("DOCUCHAIN_TEST_MONGO_URI")


def _client_or_skip():
    if not TEST_URI:
        raise unittest.SkipTest("DOCUCHAIN_TEST_MONGO_URI not set (isolated test database required)")
    if TEST_URI == os.getenv("MONGO_URI"):
        raise unittest.SkipTest("refusing: test URI equals the application MONGO_URI")
    from pymongo import MongoClient
    client = MongoClient(TEST_URI, serverSelectionTimeoutMS=2000)
    try:
        client.admin.command("ping")
    except Exception as e:
        raise unittest.SkipTest(f"test MongoDB unreachable: {type(e).__name__}")
    return client


class TestRepositoryOnMongo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = _client_or_skip()
        cls.db_name = f"docuchain_test_{uuid.uuid4().hex[:12]}"
        assert cls.db_name.startswith("docuchain_test_")
        from api.records import repository
        cls.repo = repository
        repository.use_database(cls.client[cls.db_name])

    @classmethod
    def tearDownClass(cls):
        cls.repo.use_database(None)
        if cls.db_name.startswith("docuchain_test_"):
            cls.client.drop_database(cls.db_name)

    def _doc(self, key=None):
        from api.records import model
        now = datetime.now(timezone.utc)
        return {"schema": model.SCHEMA_ID, "status": "draft", "version": 1, "created_by": "u1",
                "created_at": now, "updated_at": now, "record": model.record_from_extraction(None),
                "machine_extraction": {"school": "SYNTHETIC"}, "idempotency_key": key,
                "audit": [{"event_id": "e0", "type": "record_created"}]}

    def test_indexes_created(self):
        self.repo.insert(self._doc())
        names = {ix["name"] for ix in self.client[self.db_name]["form137_records"].list_indexes()}
        self.assertTrue({"created_by_updated", "status_updated", "request_id", "idempotent_create"} <= names)

    def test_atomic_version_and_audit(self):
        d = self.repo.insert(self._doc())
        u = self.repo.update_draft(d["_id"], 1, {"x": 1}, [{"event_id": "e1", "type": "t"}])
        self.assertEqual((u["version"], [e["event_id"] for e in u["audit"]]), (2, ["e0", "e1"]))
        self.assertIsNone(self.repo.update_draft(d["_id"], 1, {"x": 2}, [{"event_id": "e2"}]))  # stale
        cur = self.repo.find_by_id(d["_id"])
        self.assertEqual((cur["x"], len(cur["audit"])), (1, 2))          # nothing written
        self.assertEqual(cur["machine_extraction"], {"school": "SYNTHETIC"})

    def test_concurrent_writers_exactly_one_wins(self):
        d = self.repo.insert(self._doc())
        results = []
        def w(i):
            results.append(self.repo.update_draft(d["_id"], 1, {"w": i}, [{"event_id": f"w{i}"}]))
        ts = [threading.Thread(target=w, args=(i,)) for i in range(8)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(sum(r is not None for r in results), 1)
        self.assertEqual(len(self.repo.find_by_id(d["_id"])["audit"]), 2)

    def test_approved_record_not_updatable(self):
        d = self.repo.insert(self._doc())
        self.repo.update_draft(d["_id"], 1, {"status": "approved"}, [{"event_id": "a"}])
        self.assertIsNone(self.repo.update_draft(d["_id"], 2, {"x": 9}, [{"event_id": "b"}]))
        self.assertEqual(self.repo.find_by_id(d["_id"])["status"], "approved")

    def test_idempotent_insert_unique(self):
        self.repo.insert(self._doc(key="k-123456789"))
        with self.assertRaises(self.repo.DuplicateDraft) as cm:
            self.repo.insert(self._doc(key="k-123456789"))
        self.assertIsNotNone(cm.exception.existing)
        self.repo.insert(self._doc(key=None))       # unkeyed drafts never collide
        self.repo.insert(self._doc(key=None))


if __name__ == "__main__":
    unittest.main()
