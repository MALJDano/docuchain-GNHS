"""
H2 backend safeguards (synthetic data; MongoDB never contacted):
receipt key handling, drafts editable after receipt expiry, idempotent draft
creation, school_id persistence. Reuses the H1 test harness.
"""

import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND_DIR))

from api.records import receipt  # noqa: E402
from test_h1_records import ADMIN, REGISTRAR, H1Base, signed, synthetic_extraction  # noqa: E402


class TestReceiptKey(unittest.TestCase):
    def test_dev_default_secret_refused_in_production(self):
        from config import Config
        with patch.object(Config, "JWT_SECRET_KEY", receipt.DEV_DEFAULT_SECRET), \
                patch.dict(os.environ, {"RENDER": "1", "DOCUCHAIN_RECEIPT_KEY": ""}):
            st = receipt.key_status()
            self.assertFalse(st["ok"])
            rc = receipt.issue({"a": 1}, issued_to=REGISTRAR)        # extraction still works
            self.assertIsNone(rc["signature"])
            self.assertIn("not configured", rc["error"])
            with self.assertRaises(receipt.InvalidReceipt):
                receipt.verify({"a": 1, "extraction_receipt": rc}, REGISTRAR)

    def test_dev_default_allowed_locally_and_own_key_preferred(self):
        from config import Config
        with patch.object(Config, "JWT_SECRET_KEY", receipt.DEV_DEFAULT_SECRET), \
                patch.dict(os.environ, {"RENDER": "", "DOCUCHAIN_ENV": "", "DOCUCHAIN_RECEIPT_KEY": ""}):
            self.assertTrue(receipt.key_status()["ok"])
        with patch.dict(os.environ, {"DOCUCHAIN_RECEIPT_KEY": "short"}):
            self.assertFalse(receipt.key_status()["ok"])
        with patch.dict(os.environ, {"DOCUCHAIN_RECEIPT_KEY": "k" * 40, "RENDER": "1"}):
            st = receipt.key_status()
            self.assertEqual((st["source"], st["ok"]), ("DOCUCHAIN_RECEIPT_KEY", True))
            ex = {"x": 1}
            ex["extraction_receipt"] = receipt.issue(ex, issued_to=REGISTRAR)
            self.assertEqual(receipt.verify(ex, REGISTRAR)["issued_to"], REGISTRAR)

    def test_status_never_exposes_secret(self):
        with patch.dict(os.environ, {"DOCUCHAIN_RECEIPT_KEY": "s3cr3t" * 8}):
            self.assertNotIn("s3cr3t", str(receipt.key_status()))


class TestDraftLifecycleSafeguards(H1Base):
    def test_draft_editable_after_receipt_expires(self):
        rec = self.create(extraction=signed(synthetic_extraction()))
        # the receipt is only checked at creation; time passing must not lock the draft
        with patch.dict(os.environ, {"DOCUCHAIN_RECEIPT_MAX_AGE_HOURS": "0"}):
            out = self.patch_(rec["id"], 1, [{"action": "verify", "path": "student.surname"}])
        self.assertTrue(out["record"]["student"]["surname"]["verified"])
        self.assertEqual(out["source"]["integrity"], "server_signed")

    def test_repeated_create_with_same_extraction_is_idempotent(self):
        ex = signed(synthetic_extraction())
        r1 = self.client.post("/api/form137/records", json={"extraction": ex}, headers=self.h(REGISTRAR))
        r2 = self.client.post("/api/form137/records", json={"extraction": ex}, headers=self.h(REGISTRAR))
        self.assertEqual((r1.status_code, r2.status_code), (201, 200))
        self.assertEqual(r1.get_json()["id"], r2.get_json()["id"])
        self.assertEqual(len(self.repo.docs), 1)

    def test_repeated_manual_create_with_client_key_is_idempotent(self):
        body = {"client_request_id": "manual-abc12345"}
        r1 = self.client.post("/api/form137/records", json=body, headers=self.h(REGISTRAR))
        r2 = self.client.post("/api/form137/records", json=body, headers=self.h(REGISTRAR))
        self.assertEqual(r1.get_json()["id"], r2.get_json()["id"])
        # a different user with the same key gets their own draft
        r3 = self.client.post("/api/form137/records", json=body, headers=self.h(ADMIN))
        self.assertNotEqual(r3.get_json()["id"], r1.get_json()["id"])
        bad = self.client.post("/api/form137/records", json={"client_request_id": "x"}, headers=self.h(REGISTRAR))
        self.assertEqual(bad.status_code, 422)

    def test_school_id_is_a_record_field(self):
        rec = self.create()
        out = self.patch_(rec["id"], 1, [{"action": "set", "path": "school.school_id", "value": "300000"}])
        self.assertEqual(out["record"]["school"]["school_id"]["origin"], "manual_entry")


if __name__ == "__main__":
    unittest.main()
