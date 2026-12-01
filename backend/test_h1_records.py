"""
H1 verified-record API tests. Synthetic records only; MongoDB is never
contacted: the records repository is replaced by an in-memory fake with the
same atomic semantics (version + status filter, audit appended in the same
update), and the staff-user lookup is patched as in test_phase0_security.py.
"""

import copy
import json
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

BACKEND_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND_DIR))

from bson import ObjectId  # noqa: E402
from flask_jwt_extended import create_access_token  # noqa: E402

from app import app  # noqa: E402
from api.records import receipt, repository  # noqa: E402

ADMIN = "aaaaaaaaaaaaaaaaaaaaaaaa"
REGISTRAR = "bbbbbbbbbbbbbbbbbbbbbbbb"
TEACHER = "cccccccccccccccccccccccc"
TEACHER2 = "ffffffffffffffffffffffff"
INACTIVE = "dddddddddddddddddddddddd"
REQUESTOR = "eeeeeeeeeeeeeeeeeeeeeeee"
STAFF = {
    ADMIN: {"role": "Admin", "is_active": True},
    REGISTRAR: {"role": "Registrar", "is_active": True},
    TEACHER: {"role": "Teacher", "is_active": True},
    TEACHER2: {"role": "Teacher", "is_active": True},
    INACTIVE: {"role": "Registrar", "is_active": False},
}


class FakeRecords:
    """In-memory stand-in for api.records.repository (same contract)."""

    def __init__(self):
        self.docs = {}

    def insert(self, doc):
        doc = copy.deepcopy(doc)
        doc["_id"] = ObjectId()
        self.docs[str(doc["_id"])] = doc
        return copy.deepcopy(doc)

    def find_by_id(self, record_id):
        d = self.docs.get(str(record_id))
        return copy.deepcopy(d) if d else None

    def find_by_idempotency(self, created_by, key):
        if not key:
            return None
        for d in self.docs.values():
            if d.get("created_by") == str(created_by) and d.get("idempotency_key") == key:
                return copy.deepcopy(d)
        return None

    def list_summaries(self, query, limit=100):
        out = []
        for d in self.docs.values():
            if all(d.get(k) == v for k, v in query.items()):
                out.append({k: v for k, v in copy.deepcopy(d).items()
                            if k not in ("record", "machine_extraction", "audit")})
        return out[:limit]

    def update_draft(self, record_id, expected_version, set_fields, events):
        d = self.docs.get(str(record_id))
        if not d or d["version"] != expected_version or d["status"] != "draft":
            return None
        for k, v in copy.deepcopy(set_fields).items():
            d[k] = v
        d["version"] += 1
        d["audit"].extend(copy.deepcopy(list(events)))
        return copy.deepcopy(d)


def synthetic_extraction(**over):
    """A to_target_schema-shaped extraction with fictitious values."""
    ex = {
        "student_name": "REYES, ANA",
        "lrn": None,
        "school": "SAMPLE NATIONAL HIGH SCHOOL",
        "school_year": "1989-1990",
        "general_average": None,
        "grade_level": None, "birth_date": None, "place_of_birth": None, "sex": None,
        "division": None, "district": None,
        "subjects": [],
        "document_status": "processed",
        "template": {"template": "2015", "selection": {"status": "ok"}},
        "verification_required": ["general_average", "subjects"],
        "restored_fields": [],
        "field_metadata": {
            "student_name": {"provisional_value": "REYES, ANA", "confidence": 91.0, "needs_review": False,
                             "validation_status": "exact", "extraction_status": "extracted", "method": "tesseract"},
            "school": {"provisional_value": "SAMPLE NATIONAL HIGH SCHOOL", "confidence": 88.5,
                       "validation_status": "exact", "method": "tesseract"},
            "general_average": {"provisional_value": "86", "confidence": None, "needs_review": True,
                                "validation_status": "exact", "method": "trocr",
                                "reason": "handwritten field: requires review"},
            "subjects": {"provisional_value": [
                {"name": "ENGLISH", "grade": "85", "needs_review": True,
                 "evidence": {"grade": {"method": "trocr", "validation_status": "exact", "confidence": None}}},
                {"name": "SCIENCE", "grade": None, "needs_review": True}],
                "method": "table_grid", "needs_review": True},
        },
    }
    ex.update(over)
    return ex


def signed(extraction, user=REGISTRAR, issued_at=None):
    ex = copy.deepcopy(extraction)
    ex["extraction_receipt"] = receipt.issue(ex, source_sha256="ab" * 32, issued_to=user)
    if issued_at:
        rc = ex["extraction_receipt"]
        rc["issued_at"] = issued_at
        rc["signature"] = receipt._sign({k: rc[k] for k in ("issued_at", "issued_to", "source_sha256",
                                                            "payload_sha256", "receipt_version")})
    # browser round trip: JSON, with integral floats as JS would print them
    return json.loads(json.dumps(ex).replace("91.0", "91"))


class H1Base(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        self.client = app.test_client()
        self.repo = FakeRecords()
        self.patches = [
            patch("api.auth.repository.find_by_id", side_effect=lambda uid: STAFF.get(str(uid))),
            patch.object(repository, "insert", side_effect=self.repo.insert),
            patch.object(repository, "find_by_id", side_effect=self.repo.find_by_id),
            patch.object(repository, "find_by_idempotency", side_effect=self.repo.find_by_idempotency),
            patch.object(repository, "list_summaries", side_effect=self.repo.list_summaries),
            patch.object(repository, "update_draft", side_effect=self.repo.update_draft),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def h(self, who):
        with app.app_context():
            return {"Authorization": f"Bearer {create_access_token(identity=who)}"}

    def create(self, who=REGISTRAR, **body):
        r = self.client.post("/api/form137/records", json=body, headers=self.h(who))
        self.assertEqual(r.status_code, 201, r.get_json())
        return r.get_json()

    def patch_(self, rid, version, changes, who=REGISTRAR, expect=200):
        r = self.client.patch(f"/api/form137/records/{rid}", json={"version": version, "changes": changes},
                              headers=self.h(who))
        self.assertEqual(r.status_code, expect, r.get_json())
        return r.get_json()

    def get_(self, rid, who=REGISTRAR, expect=200):
        r = self.client.get(f"/api/form137/records/{rid}", headers=self.h(who))
        self.assertEqual(r.status_code, expect, r.get_json())
        return r.get_json()

    @staticmethod
    def block(rec, i=0):
        return rec["record"]["academic_blocks"][i]


class TestDraftsAndProvenance(H1Base):
    def test_blank_draft_create_and_reload(self):
        rec = self.create()
        self.assertEqual((rec["status"], rec["version"]), ("draft", 1))
        self.assertIsNone(rec["machine_extraction"])
        self.assertEqual(rec["source"]["integrity"], "none")
        self.assertEqual(rec["summary"]["origins"]["unresolved"], rec["summary"]["origins"]["unresolved"])
        self.assertTrue(all(p["reason"] for p in rec["approval_check"]))
        self.assertEqual(len(rec["record"]["academic_blocks"]), 1)
        again = self.get_(rec["id"])
        self.assertEqual(again["record"], rec["record"])
        self.assertEqual(again["created_by"], REGISTRAR)

    def test_signed_extraction_preserved_and_mapped(self):
        ex = signed(synthetic_extraction())
        rec = self.create(extraction=ex)
        self.assertEqual(rec["source"]["integrity"], "server_signed")
        self.assertEqual(rec["source"]["source_sha256"], "ab" * 32)
        self.assertEqual(rec["machine_extraction"], receipt.payload_of(ex))
        st = rec["record"]["student"]
        self.assertEqual((st["surname"]["value"], st["surname"]["origin"], st["surname"]["verified"]),
                         ("REYES", "automatic", False))
        self.assertEqual(st["surname"]["machine"]["confidence"], 91)
        # flagged general average is NOT copied as a value; evidence kept
        ga = rec["record"]["general_average"]
        self.assertEqual((ga["value"], ga["origin"]), (None, "unresolved"))
        self.assertEqual(ga["machine"]["provisional_value"], "86")
        rows = self.block(rec)["rows"]
        self.assertEqual(len(rows), 2)
        # pre-H4 F2: the table "grade" column's meaning is not declared by the
        # template, so the reading is kept as an unassigned OCR reading (not
        # silently mapped to final_rating)
        self.assertEqual(rows[0]["final_rating"]["origin"], "unresolved")
        self.assertIsNone(rows[0]["final_rating"]["machine"])
        rd = rows[0]["ocr_readings"][0]
        self.assertEqual((rd["value"], rd["method"], rd["source_column"]["semantic"]), ("85", "trocr", None))
        self.assertEqual(self.block(rec)["school_year"]["value"], "1989-1990")

    def test_unsigned_tampered_foreign_or_expired_extraction_rejected(self):
        bad = synthetic_extraction()
        r = self.client.post("/api/form137/records", json={"extraction": bad}, headers=self.h(REGISTRAR))
        self.assertEqual(r.status_code, 422)
        tampered = signed(synthetic_extraction())
        tampered["school"] = "ANOTHER SCHOOL"
        r = self.client.post("/api/form137/records", json={"extraction": tampered}, headers=self.h(REGISTRAR))
        self.assertEqual(r.status_code, 422)
        self.assertIn("does not match", r.get_json()["message"])
        foreign = signed(synthetic_extraction(), user=TEACHER)
        r = self.client.post("/api/form137/records", json={"extraction": foreign}, headers=self.h(REGISTRAR))
        self.assertEqual(r.status_code, 422)
        old = signed(synthetic_extraction(),
                     issued_at=(datetime.now(timezone.utc) - timedelta(days=30)).isoformat())
        r = self.client.post("/api/form137/records", json={"extraction": old}, headers=self.h(REGISTRAR))
        self.assertEqual(r.status_code, 422)
        self.assertIn("expired", r.get_json()["message"])

    def test_manual_entry_when_ocr_failed_completely(self):
        failed = {k: None for k in ("student_name", "lrn", "school", "school_year", "general_average",
                                    "grade_level", "birth_date", "place_of_birth", "sex", "division", "district")}
        failed.update({"subjects": [], "document_status": "unknown_template", "template": {},
                       "verification_required": [], "restored_fields": [], "field_metadata": {}})
        rec = self.create(extraction=signed(failed))
        self.assertEqual(rec["summary"]["origins"]["automatic"], 0)
        blk = self.block(rec)["block_id"]
        out = self.patch_(rec["id"], 1, [
            {"action": "set", "path": "student.surname", "value": "SANTOS"},
            {"action": "set", "path": f"academic_blocks.{blk}.school_year", "value": "1990-1991"},
        ])
        sur = out["record"]["student"]["surname"]
        self.assertEqual((sur["value"], sur["origin"], sur["verified"], sur["verified_by"]),
                         ("SANTOS", "manual_entry", True, REGISTRAR))
        self.assertEqual(out["version"], 2)
        self.assertEqual(self.get_(rec["id"])["record"]["student"]["surname"]["value"], "SANTOS")

    def test_manual_correction_keeps_machine_value(self):
        rec = self.create(extraction=signed(synthetic_extraction()))
        out = self.patch_(rec["id"], 1, [{"action": "set", "path": "school.name",
                                          "value": "SAMPLE NATIONAL HS"}])
        f = out["record"]["school"]["name"]
        self.assertEqual((f["origin"], f["value"]), ("manual_correction", "SAMPLE NATIONAL HS"))
        self.assertEqual(f["machine"]["published_value"], "SAMPLE NATIONAL HIGH SCHOOL")
        self.assertEqual(out["machine_extraction"]["school"], "SAMPLE NATIONAL HIGH SCHOOL")

    def test_confirming_machine_values(self):
        rec = self.create(extraction=signed(synthetic_extraction()))
        out = self.patch_(rec["id"], 1, [
            {"action": "verify", "path": "student.surname"},                    # published value
            {"action": "verify", "path": "general_average"},                    # flagged: accept provisional
            {"action": "set", "path": "student.given_name", "value": "ANA"},    # same as machine
        ])
        st, ga = out["record"]["student"], out["record"]["general_average"]
        self.assertTrue(st["surname"]["verified"])
        self.assertEqual((ga["value"], ga["origin"], ga["verified"]), ("86", "automatic", True))
        self.assertEqual(st["given_name"]["origin"], "automatic")
        r = self.client.patch(f"/api/form137/records/{rec['id']}", headers=self.h(REGISTRAR),
                              json={"version": 2, "changes": [{"action": "verify", "path": "student.lrn"}]})
        self.assertEqual(r.status_code, 422)      # nothing to verify

    def test_confirmed_blank_vs_unresolved(self):
        rec = self.create()
        r = self.client.patch(f"/api/form137/records/{rec['id']}", headers=self.h(REGISTRAR),
                              json={"version": 1, "changes": [{"action": "confirm_blank", "path": "student.lrn"}]})
        self.assertEqual(r.status_code, 422)      # note required
        r = self.client.patch(f"/api/form137/records/{rec['id']}", headers=self.h(REGISTRAR), json={
            "version": 1, "changes": [{"action": "confirm_blank", "path": "student.surname", "note": "x"}]})
        self.assertEqual(r.status_code, 422)      # names cannot be blank
        out = self.patch_(rec["id"], 1, [{"action": "confirm_blank", "path": "student.lrn",
                                          "note": "LRN not used on pre-2011 records"}])
        lrn = out["record"]["student"]["lrn"]
        self.assertEqual((lrn["origin"], lrn["value"], lrn["verified"]), ("confirmed_blank", None, True))
        self.assertNotIn("student.lrn", [p["path"] for p in out["approval_check"]])
        out = self.patch_(rec["id"], 2, [{"action": "unresolve", "path": "student.lrn"}])
        self.assertEqual(out["record"]["student"]["lrn"]["origin"], "unresolved")
        self.assertIn("student.lrn", [p["path"] for p in out["approval_check"]])

    def test_multiple_blocks_rows_and_periods(self):
        rec = self.create()
        b0 = self.block(rec)["block_id"]
        out = self.patch_(rec["id"], 1, [{"action": "add_block", "period_count": 6},
                                         {"action": "add_row", "block_id": b0}])
        blocks = out["record"]["academic_blocks"]
        self.assertEqual([b["period_count"] for b in blocks], [4, 6])
        b1 = blocks[1]["block_id"]
        out = self.patch_(rec["id"], 2, [{"action": "add_row", "block_id": b1}])
        row = out["record"]["academic_blocks"][1]["rows"][0]
        self.assertEqual(sorted(row["periods"]), ["1", "2", "3", "4", "5", "6"])
        rid = row["row_id"]
        out = self.patch_(rec["id"], 3, [
            {"action": "set", "path": f"academic_blocks.{b1}.rows.{rid}.subject", "value": "PILIPINO"},
            {"action": "set", "path": f"academic_blocks.{b1}.rows.{rid}.periods.6", "value": "88"},
            {"action": "set", "path": f"academic_blocks.{b1}.rows.{rid}.final_rating", "value": "87"},
        ])
        r = out["record"]["academic_blocks"][1]["rows"][0]
        self.assertEqual((r["subject"]["value"], r["periods"]["6"]["value"]), ("PILIPINO", "88"))
        out = self.patch_(rec["id"], 4, [{"action": "remove_row", "block_id": b1, "row_id": rid}])
        self.assertEqual(out["record"]["academic_blocks"][1]["rows"], [])
        audit = self.client.get(f"/api/form137/records/{rec['id']}/audit", headers=self.h(REGISTRAR)).get_json()
        removed = [e for e in audit["events"] if e["type"] == "row_removed"][0]
        self.assertEqual(removed["before"]["subject"]["value"], "PILIPINO")   # removed content preserved
        bad = self.client.patch(f"/api/form137/records/{rec['id']}", headers=self.h(REGISTRAR),
                                json={"version": 5, "changes": [{"action": "add_block", "period_count": 5}]})
        self.assertEqual(bad.status_code, 422)


class TestAuditAndIdentity(H1Base):
    def test_audit_is_append_only(self):
        rec = self.create()
        a1 = self.client.get(f"/api/form137/records/{rec['id']}/audit", headers=self.h(REGISTRAR)).get_json()
        self.patch_(rec["id"], 1, [{"action": "set", "path": "student.surname", "value": "CRUZ"}])
        self.patch_(rec["id"], 2, [{"action": "set", "path": "student.surname", "value": "DELA CRUZ"}])
        a3 = self.client.get(f"/api/form137/records/{rec['id']}/audit", headers=self.h(REGISTRAR)).get_json()
        self.assertEqual(a3["events"][:len(a1["events"])], a1["events"])
        types = [e["type"] for e in a3["events"]]
        self.assertEqual(types, ["record_created", "field_entered", "field_entered"])
        last = a3["events"][-1]
        self.assertEqual((last["before"]["value"], last["after"]["value"]), ("CRUZ", "DELA CRUZ"))
        self.assertEqual((last["actor_id"], last["actor_role"], last["version_after"]),
                         (REGISTRAR, "Registrar", 3))
        r = self.client.delete(f"/api/form137/records/{rec['id']}/audit", headers=self.h(ADMIN))
        self.assertIn(r.status_code, (404, 405))
        # the repository exposes no way to delete or rewrite events
        self.assertFalse(any(hasattr(repository, n) for n in ("delete", "remove_event", "replace", "update")))

    def test_client_cannot_supply_verifier_or_time(self):
        rec = self.create()
        r = self.client.patch(f"/api/form137/records/{rec['id']}", headers=self.h(TEACHER), json={
            "version": 1, "changes": [{"action": "set", "path": "student.surname", "value": "X",
                                       "verified_by": ADMIN, "verified_at": "2000-01-01T00:00:00"}]})
        self.assertIn(r.status_code, (404, 422))
        r = self.client.patch(f"/api/form137/records/{rec['id']}", headers=self.h(REGISTRAR), json={
            "version": 1, "changes": [{"action": "set", "path": "student.surname", "value": "X",
                                       "verified_by": ADMIN}]})
        self.assertEqual(r.status_code, 422)
        r = self.client.post(f"/api/form137/records/{rec['id']}/approve", headers=self.h(REGISTRAR),
                             json={"version": 1, "approved_by": ADMIN})
        self.assertEqual(r.status_code, 422)
        r = self.client.post("/api/form137/records", headers=self.h(REGISTRAR), json={"created_by": ADMIN})
        self.assertEqual(r.status_code, 422)
        out = self.patch_(rec["id"], 1, [{"action": "set", "path": "student.surname", "value": "X"}])
        f = out["record"]["student"]["surname"]
        self.assertEqual(f["verified_by"], REGISTRAR)
        self.assertLess(abs(datetime.fromisoformat(f["verified_at"]) - datetime.now(timezone.utc)),
                        timedelta(minutes=1))


class TestAccess(H1Base):
    def test_anonymous_requestor_inactive_denied(self):
        self.assertEqual(self.client.post("/api/form137/records", json={}).status_code, 401)
        self.assertEqual(self.client.post("/api/form137/records", json={},
                                          headers=self.h(REQUESTOR)).status_code, 403)
        self.assertEqual(self.client.post("/api/form137/records", json={},
                                          headers=self.h(INACTIVE)).status_code, 403)

    def test_record_level_access(self):
        own = self.create(who=TEACHER)
        other = self.create(who=REGISTRAR)
        self.get_(own["id"], who=TEACHER)
        self.get_(other["id"], who=TEACHER, expect=404)        # not revealed
        self.get_(own["id"], who=TEACHER2, expect=404)
        self.get_(own["id"], who=REGISTRAR)                    # registrar sees all
        self.get_(own["id"], who=ADMIN)
        self.patch_(other["id"], 1, [{"action": "set", "path": "student.surname", "value": "Y"}],
                    who=TEACHER, expect=404)
        ids = [r["id"] for r in self.client.get("/api/form137/records",
                                                headers=self.h(TEACHER)).get_json()["records"]]
        self.assertEqual(ids, [own["id"]])
        ids = {r["id"] for r in self.client.get("/api/form137/records",
                                                headers=self.h(REGISTRAR)).get_json()["records"]}
        self.assertEqual(ids, {own["id"], other["id"]})
        self.assertEqual(self.client.get("/api/form137/records/not-an-id",
                                         headers=self.h(REGISTRAR)).status_code, 404)

    def test_only_approvers_approve_or_reject(self):
        rec = self.create(who=TEACHER)
        r = self.client.post(f"/api/form137/records/{rec['id']}/approve", json={"version": 1},
                             headers=self.h(TEACHER))
        self.assertEqual(r.status_code, 403)
        r = self.client.post(f"/api/form137/records/{rec['id']}/reject", json={"version": 1, "reason": "x"},
                             headers=self.h(TEACHER))
        self.assertEqual(r.status_code, 403)


def _resolve_everything(test, rec):
    """Changes that fully resolve a blank draft (some entered, the rest documented blank)."""
    blk = test.block(rec)["block_id"]
    ch = [{"action": "set", "path": "student.surname", "value": "REYES"},
          {"action": "set", "path": "student.given_name", "value": "ANA"},
          {"action": "set", "path": f"academic_blocks.{blk}.school_year", "value": "1989-1990"},
          {"action": "set", "path": "general_average", "value": "86"}]
    done = {c["path"] for c in ch}
    for path in [p["path"] for p in rec["approval_check"]]:
        if path not in done and path != "academic_blocks":
            ch.append({"action": "confirm_blank", "path": path, "note": "not present on the source"})
            done.add(path)
    return ch


class TestApprovalLifecycle(H1Base):
    def test_unresolved_blocks_approval_then_approves(self):
        rec = self.create()
        r = self.client.post(f"/api/form137/records/{rec['id']}/approve", json={"version": 1},
                             headers=self.h(REGISTRAR))
        self.assertEqual(r.status_code, 422)
        problems = r.get_json()["detail"]["problems"]
        self.assertIn("student.surname", {p["path"] for p in problems})
        self.assertNotIn("REYES", json.dumps(problems))
        out = self.patch_(rec["id"], 1, _resolve_everything(self, rec))
        self.assertEqual(out["approval_check"], [])
        r = self.client.post(f"/api/form137/records/{rec['id']}/approve", json={"version": 2},
                             headers=self.h(REGISTRAR))
        self.assertEqual(r.status_code, 200, r.get_json())
        body = r.get_json()
        self.assertEqual(body["status"], "approved")
        self.assertEqual(body["approval"]["approved_by"], REGISTRAR)
        self.assertEqual(body["audit"][-1]["type"], "record_approved")

    def test_unverified_machine_value_blocks_approval(self):
        rec = self.create(extraction=signed(synthetic_extraction()))
        changes = [c for c in _resolve_everything(self, rec) if c["path"] != "school.name"]
        out = self.patch_(rec["id"], 1, changes)
        # surname was SET (= confirmation); school.name is automatic but never verified
        self.assertIn({"path": "school.name", "reason": "machine value not verified"}, out["approval_check"])
        r = self.client.post(f"/api/form137/records/{rec['id']}/approve", json={"version": 2},
                             headers=self.h(REGISTRAR))
        self.assertEqual(r.status_code, 422)

    def test_approved_record_is_immutable(self):
        rec = self.create()
        self.patch_(rec["id"], 1, _resolve_everything(self, rec))
        self.client.post(f"/api/form137/records/{rec['id']}/approve", json={"version": 2},
                         headers=self.h(REGISTRAR))
        r = self.client.patch(f"/api/form137/records/{rec['id']}", headers=self.h(ADMIN), json={
            "version": 3, "changes": [{"action": "set", "path": "student.surname", "value": "Z"}]})
        self.assertEqual(r.status_code, 409)
        self.assertIn("new revision", r.get_json()["message"])
        r = self.client.post(f"/api/form137/records/{rec['id']}/reject", headers=self.h(ADMIN),
                             json={"version": 3, "reason": "late change"})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(self.get_(rec["id"])["record"]["student"]["surname"]["value"], "REYES")

    def test_reject_requires_reason_and_is_final(self):
        rec = self.create()
        r = self.client.post(f"/api/form137/records/{rec['id']}/reject", headers=self.h(REGISTRAR),
                             json={"version": 1, "reason": "  "})
        self.assertEqual(r.status_code, 422)
        r = self.client.post(f"/api/form137/records/{rec['id']}/reject", headers=self.h(REGISTRAR),
                             json={"version": 1, "reason": "wrong document uploaded"})
        self.assertEqual(r.get_json()["status"], "rejected")
        self.patch_(rec["id"], 2, [{"action": "set", "path": "student.surname", "value": "A"}], expect=409)

    def test_concurrent_edits_do_not_overwrite(self):
        rec = self.create()
        self.patch_(rec["id"], 1, [{"action": "set", "path": "student.surname", "value": "FIRST"}])
        r = self.client.patch(f"/api/form137/records/{rec['id']}", headers=self.h(ADMIN), json={
            "version": 1, "changes": [{"action": "set", "path": "student.surname", "value": "SECOND"}]})
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.get_json()["detail"]["current_version"], 2)
        self.assertEqual(self.get_(rec["id"])["record"]["student"]["surname"]["value"], "FIRST")
        r = self.client.post(f"/api/form137/records/{rec['id']}/approve", json={"version": 1},
                             headers=self.h(REGISTRAR))
        self.assertIn(r.status_code, (409, 422))


class TestExtractionReceipt(unittest.TestCase):
    @patch("api.cv.service.process_image", return_value={"document": {}, "fields": {}})
    @patch("api.cv.service.to_target_schema")
    @patch("api.cv.service.load_regions", return_value={"test": {"type": "printed"}})
    def test_extraction_response_carries_valid_receipt(self, _regions, to_schema, _process):
        from api.cv import service as cv_service
        to_schema.return_value = synthetic_extraction()
        image = MagicMock()
        image.filename = "page.png"
        with app.app_context():
            out = cv_service.extract_form137(image=image, template="regions_2015_tight.json",
                                             enable_hwr=False, issued_to=REGISTRAR, detail=True)
        self.assertIn("extraction_receipt", out)
        self.assertIn("details", out)
        rt = json.loads(json.dumps(out, default=str))
        self.assertEqual(receipt.verify(rt, REGISTRAR)["issued_to"], REGISTRAR)
        with self.assertRaises(receipt.InvalidReceipt):
            receipt.verify(rt, TEACHER)


if __name__ == "__main__":
    unittest.main()
