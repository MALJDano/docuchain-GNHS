"""
Academic structure update (after H3): dynamic subject entries, regular /
summer / remedial sessions, the five required presentation fields, original
subject wording, and backward compatibility with records created before the
update. Synthetic data only; MongoDB never contacted (H1 harness).
"""

import copy
import sys
import unittest
from pathlib import Path

import numpy as np

BACKEND_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(BACKEND_DIR / "CV"))

from api.records import model  # noqa: E402
from test_h1_records import REGISTRAR, H1Base, signed, synthetic_extraction  # noqa: E402

import table_extract  # noqa: E402


class Base(H1Base):
    def audit(self, rid):
        return self.client.get(f"/api/form137/records/{rid}/audit", headers=self.h(REGISTRAR)).get_json()["events"]

    def add_block(self, doc, period_count=4, session_type=None):
        ch = {"action": "add_block", "period_count": period_count}
        if session_type:
            ch["session_type"] = session_type
        return self.patch_(doc["id"], doc["version"], [ch])

    def add_rows(self, doc, block_id, n):
        return self.patch_(doc["id"], doc["version"], [{"action": "add_row", "block_id": block_id}] * n)

    def fill(self, doc, block_id, entries):
        """entries: list of dicts of row-field -> value, applied to the block's rows in order."""
        blk = next(b for b in doc["record"]["academic_blocks"] if b["block_id"] == block_id)
        ch = []
        for row, values in zip(blk["rows"], entries):
            for k, v in values.items():
                ch.append({"action": "set", "path": f"academic_blocks.{block_id}.rows.{row['row_id']}.{k}",
                           "value": v})
        return self.patch_(doc["id"], doc["version"], ch)


class TestDynamicSubjectEntries(Base):
    def test_one_and_many_subjects_with_unseen_names_in_source_order(self):
        rec = self.create()
        b1 = self.block(rec)["block_id"]
        doc = self.add_rows(rec, b1, 1)
        doc = self.fill(doc, b1, [{"subject": "Agricultural Arts & Fishery II", "cs_ave": "83",
                                   "action_taken": "Passed", "credits_earned": "1"}])
        doc = self.add_block(doc, 0)
        b2 = doc["record"]["academic_blocks"][1]["block_id"]
        names = ["Pilipino", "Kasaysayan ng Daigdig", "Home Economics (Cookery)", "PE", "Citizen Army Training",
                 "Practical Arts", "English", "Algebra I", "General Science"]
        doc = self.add_rows(doc, b2, len(names))
        doc = self.fill(doc, b2, [{"subject": n} for n in names])
        doc = self.get_(doc["id"])
        got = [r["subject"]["value"] for r in doc["record"]["academic_blocks"][1]["rows"]]
        self.assertEqual(got, names, "original wording and order preserved; no fixed list")
        self.assertEqual(len(doc["record"]["academic_blocks"][0]["rows"]), 1)
        self.assertEqual(doc["record"]["academic_blocks"][1]["period_count"], 0)
        self.assertEqual(doc["record"]["academic_blocks"][1]["rows"][0]["periods"], {})

    def test_new_record_has_no_predefined_subjects(self):
        rec = self.create()
        self.assertEqual(self.block(rec)["rows"], [])

    def test_five_required_fields_are_separate_leaves(self):
        rec = self.create()
        b = self.block(rec)["block_id"]
        doc = self.add_rows(rec, b, 1)
        r = self.block(doc)["rows"][0]["row_id"]
        paths = {p["path"] for p in doc["approval_check"]}
        for f in ("subject", "cs_ave", "action_taken", "credits_earned"):
            self.assertIn(f"academic_blocks.{b}.rows.{r}.{f}", paths)
        self.assertIn(f"academic_blocks.{b}.grade_level", paths)   # Curriculum Year
        self.assertIn(f"academic_blocks.{b}.session_type", paths)


class TestSessions(Base):
    def test_failed_regular_then_summer_retake_both_kept(self):
        rec = self.create()
        b1 = self.block(rec)["block_id"]
        doc = self.patch_(rec["id"], 1, [
            {"action": "set", "path": f"academic_blocks.{b1}.session_type", "value": "Regular"},
            {"action": "set", "path": f"academic_blocks.{b1}.grade_level", "value": "Second Year"},
            {"action": "set", "path": f"academic_blocks.{b1}.school_year", "value": "1990-1991"},
            {"action": "add_row", "block_id": b1}, {"action": "add_row", "block_id": b1}])
        doc = self.fill(doc, b1, [
            {"curriculum_year": "II", "subject": "Mathematics II", "cs_ave": "72", "action_taken": "Failed",
             "credits_earned": "0"},
            {"curriculum_year": "II", "subject": "English II", "cs_ave": "85", "action_taken": "Passed",
             "credits_earned": "1"}])
        doc = self.add_block(doc, 0, session_type="summer")
        b2 = doc["record"]["academic_blocks"][1]["block_id"]
        doc = self.patch_(doc["id"], doc["version"], [
            {"action": "set", "path": f"academic_blocks.{b2}.school_year", "value": "Summer 1991"},
            {"action": "set", "path": f"academic_blocks.{b2}.grade_level", "value": "Second Year"},
            {"action": "add_row", "block_id": b2}])
        doc = self.fill(doc, b2, [{"curriculum_year": "II", "subject": "Mathematics II", "cs_ave": "80",
                                   "action_taken": "Passed", "credits_earned": "1"}])
        doc = self.get_(doc["id"])
        blocks = doc["record"]["academic_blocks"]
        self.assertEqual(blocks[0]["session_type"]["value"], "regular")
        self.assertEqual(blocks[1]["session_type"]["value"], "summer")
        self.assertEqual(blocks[1]["session_type"]["origin"], "manual_entry")
        self.assertEqual(blocks[1]["session_type"]["verified_by"], REGISTRAR)
        entries = model.academic_entries(doc["record"])
        math = [e for e in entries if e["subject"] == "Mathematics II"]
        self.assertEqual([(e["session_type"], e["cs_ave"], e["action_taken"]) for e in math],
                         [("regular", "72", "Failed"), ("summer", "80", "Passed")],
                         "the failing attempt is never overwritten or merged")
        self.assertEqual(len(entries), 3)
        self.assertEqual(entries[0]["curriculum_year"], "II")
        self.assertEqual(entries[0]["classified_as"], "Second Year")
        self.assertEqual(blocks[0]["rows"][0]["cs_ave"]["value"], "72")

    def test_repeated_subject_across_years_and_varied_block_counts(self):
        rec = self.create()
        doc = rec
        for pc in (4, 2, 0, 6):
            doc = self.add_block(doc, pc)
        blocks = doc["record"]["academic_blocks"]
        self.assertEqual(len(blocks), 5)
        for blk in blocks:
            doc = self.add_rows(doc, blk["block_id"], 1)
            doc = self.fill(doc, blk["block_id"], [{"subject": "English"}])
        entries = model.academic_entries(self.get_(doc["id"])["record"])
        self.assertEqual([e["subject"] for e in entries], ["English"] * 5)
        self.assertEqual(len({e["row_id"] for e in entries}), 5)

    def test_session_type_vocabulary(self):
        rec = self.create()
        b = self.block(rec)["block_id"]
        p = f"academic_blocks.{b}.session_type"
        doc = self.patch_(rec["id"], 1, [{"action": "set", "path": p, "value": "other: Night class"}])
        self.assertEqual(self.block(doc)["session_type"]["value"], "other: Night class")
        for bad in ("holiday", "other", "other:   "):
            self.patch_(doc["id"], doc["version"], [{"action": "set", "path": p, "value": bad}], expect=422)
        self.patch_(doc["id"], doc["version"], [{"action": "add_block", "session_type": "weekend"}], expect=422)

    def test_audit_records_session_block_and_entries(self):
        rec = self.create()
        doc = self.add_block(rec, 2, session_type="remedial")
        types = [e["type"] for e in self.audit(doc["id"])]
        self.assertIn("block_added", types)
        ev = [e for e in self.audit(doc["id"]) if e["type"] == "block_added"][-1]
        self.assertEqual(ev["after"]["session_type"], "remedial")
        self.assertEqual(ev["actor_id"], REGISTRAR)


class TestOcrEvidence(Base):
    def test_extracted_subject_wording_kept_and_unreadable_entered_manually(self):
        ex = synthetic_extraction()
        ex["field_metadata"]["subjects"]["provisional_value"] = [
            {"name": "MATHEMETICS", "grade": "85", "subject_suggestion": "MATHEMATICS", "needs_review": True},
            {"name": "Agri Arts", "grade": None, "needs_review": True},
        ]
        rec = self.create(extraction=signed(ex))
        blk = self.block(rec)
        r0, r1 = blk["rows"]
        self.assertEqual(r0["subject"]["origin"], "unresolved", "uncertain reading never auto-accepted")
        self.assertEqual(r0["subject"]["machine"]["provisional_value"], "MATHEMETICS")
        self.assertEqual(r0["subject"]["machine"]["suggested_value"], "MATHEMATICS")
        self.assertEqual(rec["record"]["source_documents"][0]["document_sha256"], "ab" * 32)
        self.assertEqual(blk["placements"][0]["document_id"], rec["record"]["source_documents"][0]["document_id"])
        self.assertIsNone(blk["placements"][0]["panel_label"], "panel never invented")
        # registrar keeps the wording on the paper; enters the unreadable grade by hand
        b = blk["block_id"]
        # registrar confirms row 1's reading as written (explicit Confirm = verify) and
        # enters row 2's unreadable grade by hand; nothing else changes
        doc = self.patch_(rec["id"], rec["version"], [
            {"action": "verify", "path": f"academic_blocks.{b}.rows.{r0['row_id']}.subject"},
            {"action": "set", "path": f"academic_blocks.{b}.rows.{r1['row_id']}.final_rating", "value": "79"},
        ])
        rows = self.block(self.get_(doc["id"]))["rows"]
        self.assertEqual(rows[0]["subject"]["value"], "MATHEMETICS", "confirm adopts the reading, not the suggestion")
        self.assertEqual(rows[0]["subject"]["verified_by"], REGISTRAR)
        self.assertEqual(rows[1]["final_rating"]["origin"], "manual_entry")
        self.assertEqual(rows[1]["subject"]["origin"], "unresolved", "other cells unaffected")
        self.assertEqual(rows[0]["final_rating"]["origin"], "unresolved", "uncertain grade still awaits review")

    def test_manual_block_has_no_source_association(self):
        rec = self.create()
        self.assertEqual(self.block(rec)["placements"], [])
        self.assertEqual(rec["record"]["source_documents"], [])


class TestBackwardCompatibility(Base):
    def _old_shape(self, rec):
        rec = copy.deepcopy(rec)
        for blk in rec["academic_blocks"]:
            blk.pop("session_type", None)
            blk.pop("placements", None)
            for row in blk["rows"]:
                row.pop("ocr_readings", None)
                for f in ("curriculum_year", "cs_ave", "action_taken", "credits_earned"):
                    row.pop(f, None)
        rec.pop("source_documents", None)
        return rec

    def _insert(self, status):
        r = model.empty_record()
        blk = model.new_block(4)
        blk["rows"].append(model.new_row(4))
        r["academic_blocks"].append(blk)
        old = self._old_shape(r)
        doc = {"schema": model.SCHEMA_ID, "status": status, "version": 1, "record": old,
               "created_by": REGISTRAR, "audit": [], "approval": None, "rejection": None}
        return self.repo.insert(doc), blk

    def test_old_draft_upgraded_on_read_and_persisted_with_audit(self):
        stored, blk = self._insert("draft")
        rid = str(stored["_id"])
        doc = self.get_(rid)
        row = self.block(doc)["rows"][0]
        self.assertEqual(row["cs_ave"]["origin"], "unresolved")
        self.assertIn(f"academic_blocks.{blk['block_id']}.session_type", {p["path"] for p in doc["approval_check"]})
        self.assertNotIn("cs_ave", self.repo.docs[rid]["record"]["academic_blocks"][0]["rows"][0],
                         "reading does not write")
        doc = self.patch_(rid, 1, [{"action": "set", "path": f"academic_blocks.{blk['block_id']}.session_type",
                                    "value": "regular"}])
        self.assertIn("cs_ave", self.repo.docs[rid]["record"]["academic_blocks"][0]["rows"][0])
        up = [e for e in self.audit(rid) if e["type"] == "record_schema_upgraded"]
        self.assertEqual(len(up), 1)
        self.assertTrue(any(p.endswith(".cs_ave") for p in up[0]["after"]["added_unresolved"]))

    def test_old_draft_cannot_be_approved_without_new_fields(self):
        stored, _ = self._insert("draft")
        r = self.client.post(f"/api/form137/records/{stored['_id']}/approve", json={"version": 1},
                             headers=self.h(REGISTRAR))
        self.assertEqual(r.status_code, 422)
        self.assertTrue(any(p["path"].endswith(".credits_earned") for p in r.get_json()["detail"]["problems"]))

    def test_approved_old_record_is_served_unchanged(self):
        stored, _ = self._insert("approved")
        doc = self.get_(str(stored["_id"]))
        self.assertNotIn("cs_ave", self.block(doc)["rows"][0])
        self.assertNotIn("session_type", self.block(doc))
        self.assertNotIn("approval_check", doc)
        self.assertIn("summary", doc)


class TestSubjectReadingOcr(unittest.TestCase):
    def test_wording_preserved_gazetteer_only_suggests(self):
        self.assertEqual(table_extract._subject_reading("MATHEMETICS"), ("MATHEMETICS", "MATHEMATICS"))
        self.assertEqual(table_extract._subject_reading("• Kasaysayan ng Daigdig"), ("Kasaysayan ng Daigdig", None))
        self.assertEqual(table_extract._subject_reading("*Araling Panlipunan"), ("Araling Panlipunan", None))
        self.assertTrue(table_extract._keep_subject_row("PE"))
        self.assertFalse(table_extract._keep_subject_row("~"))
        self.assertFalse(table_extract._keep_subject_row("7"))

    def test_row_marks_suggestion_for_review(self):
        row = table_extract._row("MATHEMETICS", "85", {}, {}, "MATHEMATICS")
        self.assertEqual(row["name"], "MATHEMETICS")
        self.assertEqual(row["subject_suggestion"], "MATHEMATICS")
        self.assertTrue(row["needs_review"])
        self.assertNotIn("subject_suggestion", table_extract._row("PE", None, {}, {}))

    def test_open_grid_keeps_unfamiliar_subject_text(self):
        # synthetic blank crop with a stub recognizer: no image content from any student
        crop = np.full((400, 600), 255, np.uint8)
        for y in (120, 200, 280):
            crop[y - 8:y + 8, 20:240] = 0
        reads = iter(["SCIENCF", "Agri Arts", "PE"])
        res = table_extract.extract_subjects_open_grid(
            crop, recognize=lambda c: {"value": next(reads, ""), "confidence": None},
            recognize_grade=lambda c: {"value": "", "confidence": None})
        names = [r["name"] for r in res["subjects"]]
        for n in names:
            self.assertIn(n, ("SCIENCF", "Agri Arts", "PE"), "never replaced by a gazetteer subject")


if __name__ == "__main__":
    unittest.main()
