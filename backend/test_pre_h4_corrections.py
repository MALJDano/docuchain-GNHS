"""
Pre-H4 corrections (H3 review F1-F3 + hierarchy). Synthetic data only;
MongoDB never contacted (H1 harness).

F1  Curriculum Year is a per-row field; block.grade_level is "Classified as".
F2  OCR readings whose printed column is unknown stay visible and unassigned;
    the original reading never changes.
F3  blank / unreadable / not_on_form / source_unavailable are distinct;
    "not on this form" is refused where OCR saw writing.
H   record -> source documents -> pages; blocks are placed on pages (several
    panels per page; a block may span regions); nothing is invented.
"""

import copy
import sys
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND_DIR))

from api.records import model  # noqa: E402
from test_h1_records import REGISTRAR, H1Base, signed, synthetic_extraction  # noqa: E402


def extraction_with_rows(semantic=None, rows=None):
    ex = synthetic_extraction()
    ex["field_metadata"]["subjects"]["provisional_value"] = rows or [
        {"name": "Algebra I", "grade": "84", "needs_review": True,
         "evidence": {"grade": {"method": "trocr", "confidence": 61.5, "validation_status": "exact"}}},
        {"name": "Pilipino I", "grade": None, "needs_review": True,
         "evidence": {"grade": {"method": "trocr", "extraction_status": "unreadable"}}},
    ]
    ex["field_metadata"]["subjects"]["columns"] = {
        "subject": {"index": 1, "semantic": "subject", "label": None},
        "grade": {"index": 6, "semantic": semantic, "label": None}}
    return ex


class Base(H1Base):
    def audit(self, rid):
        return self.client.get(f"/api/form137/records/{rid}/audit", headers=self.h(REGISTRAR)).get_json()["events"]

    def P(self, doc, changes, expect=200):
        return self.patch_(doc["id"], doc["version"], changes, expect=expect)

    @staticmethod
    def rp(b, r, leaf):
        return f"academic_blocks.{b}.rows.{r}.{leaf}"


class TestCurriculumYear(Base):
    def test_per_row_independent_and_multiple_in_one_block(self):
        rec = self.create()
        b = self.block(rec)["block_id"]
        doc = self.P(rec, [{"action": "add_row", "block_id": b}] * 3 +
                     [{"action": "set", "path": f"academic_blocks.{b}.grade_level", "value": "Second Year"}])
        r1, r2, r3 = [r["row_id"] for r in self.block(doc)["rows"]]
        doc = self.P(doc, [
            {"action": "set", "path": self.rp(b, r1, "curriculum_year"), "value": "II"},
            {"action": "set", "path": self.rp(b, r2, "curriculum_year"), "value": "I"},   # back subject
            {"action": "confirm_blank", "path": self.rp(b, r3, "curriculum_year"), "reason": "blank",
             "note": "not written for this entry"}])
        rows = self.block(self.get_(doc["id"]))["rows"]
        self.assertEqual([r["curriculum_year"]["value"] for r in rows], ["II", "I", None])
        self.assertEqual(rows[2]["curriculum_year"]["blank_reason"], "blank")
        self.assertEqual(self.block(doc)["grade_level"]["value"], "Second Year", "Classified as unaffected")
        self.assertEqual([r["row_id"] for r in rows], [r1, r2, r3])
        entries = model.academic_entries(self.get_(doc["id"])["record"])
        self.assertEqual([(e["curriculum_year"], e["classified_as"]) for e in entries],
                         [("II", "Second Year"), ("I", "Second Year"), (None, "Second Year")])
        self.assertEqual(entries[2]["states"]["curriculum_year"], "blank")

    def test_never_derived_from_classified_as_or_school_year(self):
        rec = self.create(extraction=signed(extraction_with_rows()))
        for row in self.block(rec)["rows"]:
            self.assertEqual(row["curriculum_year"]["origin"], "unresolved")
            self.assertIsNone(row["curriculum_year"]["value"])
        self.assertIn(self.rp(self.block(rec)["block_id"], self.block(rec)["rows"][0]["row_id"], "curriculum_year"),
                      {p["path"] for p in rec["approval_check"]})


class TestOcrReadings(Base):
    def test_unknown_column_reading_kept_unassigned_with_identification(self):
        rec = self.create(extraction=signed(extraction_with_rows(semantic=None)))
        row0, row1 = self.block(rec)["rows"]
        for leaf in ("final_rating", "cs_ave"):
            self.assertIsNone(row0[leaf]["machine"], f"{leaf}: no silent mapping")
            self.assertEqual(row0[leaf]["origin"], "unresolved")
        rd = row0["ocr_readings"][0]
        self.assertEqual(rd["value"], "84")
        self.assertEqual(rd["source_column"], {"extracted_as": "grade", "index": 6, "label": None,
                                               "semantic": None, "row_index": 0})
        self.assertEqual(rd["confidence"], 61.5)
        self.assertEqual(row0["subject"]["machine"]["source_column"]["index"], 1)
        # unreadable cell: reading kept (no value) so the ink evidence is not lost
        self.assertIsNone(row1["ocr_readings"][0]["value"])

    def test_declared_column_semantic_maps_to_that_field_only(self):
        rec = self.create(extraction=signed(extraction_with_rows(semantic="final_rating")))
        row0 = self.block(rec)["rows"][0]
        self.assertEqual(row0["final_rating"]["machine"]["provisional_value"], "84")
        self.assertEqual(row0["final_rating"]["machine"]["source_column"]["semantic"], "final_rating")
        self.assertIsNone(row0["cs_ave"]["machine"], "never copied into CS AVE.")
        self.assertEqual(row0["ocr_readings"], [])

    def test_original_reading_unchanged_after_registrar_edits(self):
        rec = self.create(extraction=signed(extraction_with_rows()))
        b = self.block(rec)["block_id"]
        r0 = self.block(rec)["rows"][0]
        reading = copy.deepcopy(r0["ocr_readings"][0])
        machine_before = copy.deepcopy(rec["machine_extraction"])
        doc = self.P(rec, [{"action": "assign_reading", "path": self.rp(b, r0["row_id"], "final_rating"),
                            "reading_id": reading["reading_id"]}])
        fr = self.block(doc)["rows"][0]["final_rating"]
        self.assertEqual((fr["value"], fr["origin"], fr["verified_by"]), ("84", "automatic", REGISTRAR))
        self.assertEqual(fr["machine"]["assigned_from_reading"], reading["reading_id"])
        # registrar then corrects it after re-reading the paper
        doc = self.P(doc, [{"action": "set", "path": self.rp(b, r0["row_id"], "final_rating"), "value": "86"},
                           {"action": "set", "path": self.rp(b, r0["row_id"], "cs_ave"), "value": "85"}])
        doc = self.get_(doc["id"])
        row = self.block(doc)["rows"][0]
        self.assertEqual(row["final_rating"]["origin"], "manual_correction")
        self.assertEqual(row["final_rating"]["machine"]["value"], "84", "machine reading kept on the cell")
        self.assertEqual(row["ocr_readings"][0], reading, "the original reading never changes")
        self.assertEqual(doc["machine_extraction"], machine_before)
        ev = [e for e in self.audit(doc["id"]) if e["type"] == "ocr_reading_assigned"]
        self.assertEqual(ev[0]["reading_id"], reading["reading_id"])

    def test_assign_reading_guards(self):
        rec = self.create(extraction=signed(extraction_with_rows()))
        b = self.block(rec)["block_id"]
        r0, r1 = self.block(rec)["rows"]
        rd0, rd1 = r0["ocr_readings"][0]["reading_id"], r1["ocr_readings"][0]["reading_id"]
        # another row's reading
        self.P(rec, [{"action": "assign_reading", "path": self.rp(b, r1["row_id"], "cs_ave"), "reading_id": rd0}],
               expect=422)
        # empty (unreadable) reading
        self.P(rec, [{"action": "assign_reading", "path": self.rp(b, r1["row_id"], "cs_ave"), "reading_id": rd1}],
               expect=422)
        # not a row cell
        self.P(rec, [{"action": "assign_reading", "path": "general_average", "reading_id": rd0}], expect=422)


class TestSourceAvailability(Base):
    def test_four_states_are_distinct_and_cleared_by_set(self):
        rec = self.create()
        b = self.block(rec)["block_id"]
        doc = self.P(rec, [{"action": "add_row", "block_id": b}])
        r = self.block(doc)["rows"][0]["row_id"]
        doc = self.P(doc, [
            {"action": "confirm_blank", "path": self.rp(b, r, "cs_ave"), "reason": "blank", "note": "empty"},
            {"action": "confirm_blank", "path": self.rp(b, r, "action_taken"), "reason": "unreadable",
             "note": "ink smudged"},
            {"action": "confirm_blank", "path": self.rp(b, r, "units"), "reason": "not_on_form",
             "note": "no units column"},
            {"action": "confirm_blank", "path": self.rp(b, r, "remarks"), "reason": "source_unavailable",
             "note": "corner torn"}])
        row = self.block(doc)["rows"][0]
        self.assertEqual([row[f]["blank_reason"] for f in ("cs_ave", "action_taken", "units", "remarks")],
                         ["blank", "unreadable", "not_on_form", "source_unavailable"])
        self.P(doc, [{"action": "confirm_blank", "path": self.rp(b, r, "credits_earned"), "reason": "lost",
                      "note": "x"}], expect=422)
        doc = self.P(doc, [{"action": "set", "path": self.rp(b, r, "action_taken"), "value": "Passed"}])
        self.assertIsNone(self.block(doc)["rows"][0]["action_taken"]["blank_reason"])
        ev = [e for e in self.audit(doc["id"]) if e["type"] == "field_confirmed_blank"]
        self.assertEqual({e["after"]["blank_reason"] for e in ev},
                         {"blank", "unreadable", "not_on_form", "source_unavailable"})

    def test_not_on_form_refused_where_ocr_saw_writing(self):
        ex = extraction_with_rows(semantic="final_rating", rows=[
            {"name": "Algebra I", "grade": None, "needs_review": True,
             "evidence": {"grade": {"method": "trocr", "raw": "8~"}}}])
        rec = self.create(extraction=signed(ex))
        b = self.block(rec)["block_id"]
        r = self.block(rec)["rows"][0]["row_id"]
        err = self.P(rec, [{"action": "confirm_blank", "path": self.rp(b, r, "final_rating"),
                            "reason": "not_on_form", "note": "column absent"}], expect=422)
        self.assertIn("unreadable", err["message"])
        doc = self.P(rec, [{"action": "confirm_blank", "path": self.rp(b, r, "final_rating"),
                            "reason": "unreadable", "note": "cannot read"}])
        self.assertEqual(self.block(doc)["rows"][0]["final_rating"]["blank_reason"], "unreadable")

    def test_default_reason_is_blank_for_existing_clients(self):
        rec = self.create()
        doc = self.P(rec, [{"action": "confirm_blank", "path": "student.lrn", "note": "pre-2011"}])
        self.assertEqual(doc["record"]["student"]["lrn"]["blank_reason"], "blank")


class TestHierarchy(Base):
    def _two_panel_page(self):
        rec = self.create()
        b1 = self.block(rec)["block_id"]
        doc = self.P(rec, [{"action": "add_document", "label": "Form 137 (photocopy)"},
                           {"action": "add_block", "period_count": 4, "session_type": "regular"}])
        d = doc["record"]["source_documents"][0]["document_id"]
        doc = self.P(doc, [{"action": "add_page", "document_id": d, "page_number": 1},
                           {"action": "add_page", "document_id": d, "page_number": 2}])
        p1, p2 = [p["page_id"] for p in doc["record"]["source_documents"][0]["pages"]]
        b2 = doc["record"]["academic_blocks"][1]["block_id"]
        return doc, b1, b2, d, p1, p2

    def test_two_panels_on_one_page_and_a_block_spanning_regions(self):
        doc, b1, b2, d, p1, p2 = self._two_panel_page()
        doc = self.P(doc, [
            {"action": "set_block_placement", "block_id": b1,
             "placements": [{"document_id": d, "page_id": p1, "panel_label": "left panel"}]},
            {"action": "set_block_placement", "block_id": b2,
             "placements": [{"document_id": d, "page_id": p1, "panel_label": "right panel"},
                            {"document_id": d, "page_id": p2, "panel_label": "continued"}]}])
        doc = self.get_(doc["id"])
        blocks = doc["record"]["academic_blocks"]
        self.assertEqual(blocks[0]["placements"][0]["page_id"], blocks[1]["placements"][0]["page_id"])
        self.assertEqual(len(blocks[1]["placements"]), 2)
        ev = [e for e in self.audit(doc["id"]) if e["type"] == "block_placement_changed"]
        self.assertEqual(ev[0]["before"], [])

    def test_multiple_documents_and_validation(self):
        doc, b1, b2, d, p1, _ = self._two_panel_page()
        doc = self.P(doc, [{"action": "add_document", "label": "Transcript, second school"}])
        d2 = doc["record"]["source_documents"][1]["document_id"]
        self.assertEqual(len(doc["record"]["source_documents"]), 2)
        self.P(doc, [{"action": "add_page", "document_id": d, "page_number": 1}], expect=422)   # duplicate
        self.P(doc, [{"action": "add_page", "document_id": d, "page_number": 0}], expect=422)
        self.P(doc, [{"action": "set_block_placement", "block_id": b1,
                      "placements": [{"document_id": d2, "page_id": p1}]}], expect=422)       # page of another doc
        self.P(doc, [{"action": "set_block_placement", "block_id": b1,
                      "placements": [{"document_id": d, "page_id": p1, "panel": 1}]}], expect=422)
        doc = self.P(doc, [{"action": "add_page", "document_id": d2}])                       # page number unknown
        self.assertIsNone(doc["record"]["source_documents"][1]["pages"][0]["page_number"])

    def test_extraction_creates_one_document_page_and_placement_without_panel(self):
        rec = self.create(extraction=signed(extraction_with_rows()))
        docs = rec["record"]["source_documents"]
        self.assertEqual(len(docs), 1)
        self.assertEqual(docs[0]["origin"], "extraction")
        self.assertIsNone(docs[0]["pages"][0]["page_number"], "page number not stated -> unknown")
        self.assertEqual(self.block(rec)["placements"][0]["page_id"], docs[0]["pages"][0]["page_id"])
        self.assertIsNone(self.block(rec)["placements"][0]["panel_label"])


class TestCompatibilityAndImmutability(Base):
    def _insert(self, rec, status):
        doc = {"schema": model.SCHEMA_ID, "status": status, "version": 1, "record": rec,
               "created_by": REGISTRAR, "audit": [], "approval": None, "rejection": None}
        return str(self.repo.insert(doc)["_id"])

    def _interim_shape(self):
        """A draft shaped like the previous step: block.source, no curriculum_year, no readings."""
        r = model.empty_record()
        r.pop("source_documents")
        blk = model.new_block(4)
        blk.pop("placements")
        blk["source"] = {"document_sha256": "cd" * 32, "page": None}
        blk["grade_level"] = model.field("First Year", "manual_entry", verified=True)
        row = model.new_row(4)
        row.pop("ocr_readings")
        row.pop("curriculum_year")
        blk["rows"].append(row)
        r["academic_blocks"].append(blk)
        return r

    def test_interim_draft_upgraded_without_derivation(self):
        rid = self._insert(self._interim_shape(), "draft")
        doc = self.get_(rid)
        blk = self.block(doc)
        self.assertEqual(blk["rows"][0]["curriculum_year"]["origin"], "unresolved")
        self.assertIsNone(blk["rows"][0]["curriculum_year"]["value"], "not copied from Classified as")
        self.assertEqual(doc["record"]["source_documents"][0]["document_sha256"], "cd" * 32)
        self.assertEqual(blk["placements"][0]["document_id"], doc["record"]["source_documents"][0]["document_id"])
        self.assertNotIn("source", blk)
        self.assertIn("source", self.repo.docs[rid]["record"]["academic_blocks"][0], "read does not write")
        doc = self.patch_(rid, 1, [{"action": "set", "path": "student.surname", "value": "REYES"}])
        up = [e for e in self.audit(rid) if e["type"] == "record_schema_upgraded"][0]
        self.assertTrue(any(p.endswith(".curriculum_year") for p in up["after"]["added_unresolved"]))

    def test_approved_record_never_modified(self):
        stored = self._interim_shape()
        rid = self._insert(copy.deepcopy(stored), "approved")
        doc = self.get_(rid)
        self.assertEqual(doc["record"], stored, "served exactly as stored")
        b = stored["academic_blocks"][0]["block_id"]
        for ch in ({"action": "add_document", "label": "x"},
                   {"action": "set_block_placement", "block_id": b, "placements": []},
                   {"action": "confirm_blank", "path": "student.lrn", "reason": "blank", "note": "x"}):
            self.patch_(rid, 1, [ch], expect=409)
        self.assertEqual(self.repo.docs[rid]["record"], stored)
        self.assertEqual(self.repo.docs[rid]["version"], 1)


if __name__ == "__main__":
    unittest.main()
