"""
H3 editable academic tables - backend tests (synthetic data; MongoDB never
contacted). Reuses the H1 harness: blocks and rows are added, removed and
re-counted through the existing PATCH change actions, removals stay in the
audit, ids are stable, and Approve/Reject visibility hints match the
server's own authorization.
"""

import sys
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BACKEND_DIR))

from test_h1_records import ADMIN, REGISTRAR, TEACHER, H1Base  # noqa: E402


class H3Base(H1Base):
    def audit(self, rid, who=REGISTRAR):
        r = self.client.get(f"/api/form137/records/{rid}/audit", headers=self.h(who))
        self.assertEqual(r.status_code, 200, r.get_json())
        return r.get_json()["events"]

    def blocks(self, doc):
        return doc["record"]["academic_blocks"]


class TestBlocksAndRows(H3Base):
    def test_multiple_blocks_repeated_levels_and_period_counts(self):
        rec = self.create()
        b0 = self.block(rec)["block_id"]
        doc = rec
        for pc in (2, 3, 6):
            doc = self.patch_(doc["id"], doc["version"], [{"action": "add_block", "period_count": pc}])
        blocks = self.blocks(doc)
        self.assertEqual([b["period_count"] for b in blocks], [4, 2, 3, 6])
        self.assertEqual(blocks[0]["block_id"], b0, "existing block id must not change")
        # repeated year level + per-block school, on two different blocks
        b1, b2 = blocks[1]["block_id"], blocks[2]["block_id"]
        doc = self.patch_(doc["id"], doc["version"], [
            {"action": "set", "path": f"academic_blocks.{b1}.grade_level", "value": "First Year"},
            {"action": "set", "path": f"academic_blocks.{b2}.grade_level", "value": "First Year"},
            {"action": "set", "path": f"academic_blocks.{b2}.school", "value": "SAMPLE ANNEX SCHOOL"},
            {"action": "add_row", "block_id": b2},
        ])
        doc = self.get_(doc["id"])
        blk2 = self.blocks(doc)[2]
        self.assertEqual(blk2["school"]["value"], "SAMPLE ANNEX SCHOOL")
        self.assertEqual(sorted(blk2["rows"][0]["periods"]), ["1", "2", "3"])
        self.assertEqual(self.blocks(doc)[1]["grade_level"]["value"], "First Year")

    def test_invalid_period_count_rejected(self):
        rec = self.create()
        self.patch_(rec["id"], 1, [{"action": "add_block", "period_count": 5}], expect=422)

    def test_row_ids_stable_after_removing_a_middle_row(self):
        rec = self.create()
        b = self.block(rec)["block_id"]
        doc = self.patch_(rec["id"], 1, [{"action": "add_row", "block_id": b}] * 3)
        r1, r2, r3 = [r["row_id"] for r in self.block(doc)["rows"]]
        doc = self.patch_(doc["id"], doc["version"], [
            {"action": "set", "path": f"academic_blocks.{b}.rows.{r3}.subject", "value": "MATH"},
            {"action": "remove_row", "block_id": b, "row_id": r2},
        ])
        rows = self.block(doc)["rows"]
        self.assertEqual([r["row_id"] for r in rows], [r1, r3])
        self.assertEqual(rows[1]["subject"]["value"], "MATH", "value follows the row id, not the index")

    def test_removed_block_and_row_preserved_in_audit(self):
        rec = self.create()
        b = self.block(rec)["block_id"]
        doc = self.patch_(rec["id"], 1, [{"action": "add_row", "block_id": b},
                                         {"action": "add_block", "period_count": 2}])
        r = self.block(doc)["rows"][0]["row_id"]
        b2 = self.blocks(doc)[1]["block_id"]
        doc = self.patch_(doc["id"], doc["version"], [
            {"action": "set", "path": f"academic_blocks.{b}.rows.{r}.subject", "value": "ENGLISH"},
            {"action": "set", "path": f"academic_blocks.{b}.rows.{r}.periods.1", "value": "85"},
            {"action": "set", "path": f"academic_blocks.{b2}.school_year", "value": "1990-1991"},
        ])
        doc = self.patch_(doc["id"], doc["version"], [{"action": "remove_row", "block_id": b, "row_id": r},
                                                      {"action": "remove_block", "block_id": b2}])
        events = self.audit(doc["id"])
        row_ev = next(e for e in events if e["type"] == "row_removed")
        blk_ev = next(e for e in events if e["type"] == "block_removed")
        self.assertEqual(row_ev["before"]["subject"]["value"], "ENGLISH")
        self.assertEqual(row_ev["before"]["periods"]["1"]["value"], "85")
        self.assertEqual(blk_ev["before"]["school_year"]["value"], "1990-1991")
        self.assertEqual(row_ev["actor_id"], REGISTRAR)

    def test_units_and_remarks_persist(self):
        rec = self.create()
        b = self.block(rec)["block_id"]
        doc = self.patch_(rec["id"], 1, [{"action": "add_row", "block_id": b}])
        r = self.block(doc)["rows"][0]["row_id"]
        doc = self.patch_(doc["id"], doc["version"], [
            {"action": "set", "path": f"academic_blocks.{b}.rows.{r}.units", "value": "1.5"},
            {"action": "confirm_blank", "path": f"academic_blocks.{b}.rows.{r}.remarks",
             "note": "Blank in source: no remark written"},
        ])
        row = self.block(self.get_(doc["id"]))["rows"][0]
        self.assertEqual(row["units"]["value"], "1.5")
        self.assertEqual(row["units"]["origin"], "manual_entry")
        self.assertEqual(row["remarks"]["origin"], "confirmed_blank")


class TestPeriodCountChange(H3Base):
    def _with_row(self):
        rec = self.create()
        b = self.block(rec)["block_id"]
        doc = self.patch_(rec["id"], 1, [{"action": "add_row", "block_id": b}])
        return doc, b, self.block(doc)["rows"][0]["row_id"]

    def test_increase_keeps_grades_and_adds_unresolved_periods(self):
        doc, b, r = self._with_row()
        doc = self.patch_(doc["id"], doc["version"], [
            {"action": "set", "path": f"academic_blocks.{b}.rows.{r}.periods.2", "value": "88"}])
        doc = self.patch_(doc["id"], doc["version"],
                          [{"action": "set_period_count", "block_id": b, "period_count": 6}])
        periods = self.block(doc)["rows"][0]["periods"]
        self.assertEqual(sorted(periods, key=int), ["1", "2", "3", "4", "5", "6"])
        self.assertEqual(periods["2"]["value"], "88")
        self.assertEqual(periods["6"]["origin"], "unresolved")

    def test_decrease_refused_when_a_dropped_period_holds_data(self):
        doc, b, r = self._with_row()
        doc = self.patch_(doc["id"], doc["version"], [
            {"action": "set", "path": f"academic_blocks.{b}.rows.{r}.periods.4", "value": "90"}])
        err = self.patch_(doc["id"], doc["version"],
                          [{"action": "set_period_count", "block_id": b, "period_count": 2}], expect=422)
        self.assertIn("cannot reduce", err["message"])
        self.assertEqual(self.get_(doc["id"])["version"], doc["version"], "nothing changed")

    def test_decrease_refused_for_confirmed_blank_period(self):
        doc, b, r = self._with_row()
        doc = self.patch_(doc["id"], doc["version"], [
            {"action": "confirm_blank", "path": f"academic_blocks.{b}.rows.{r}.periods.3", "note": "blank"}])
        self.patch_(doc["id"], doc["version"],
                    [{"action": "set_period_count", "block_id": b, "period_count": 2}], expect=422)

    def test_decrease_allowed_for_untouched_periods_and_audited(self):
        doc, b, r = self._with_row()
        doc = self.patch_(doc["id"], doc["version"], [
            {"action": "set", "path": f"academic_blocks.{b}.rows.{r}.periods.1", "value": "81"},
            {"action": "set_period_count", "block_id": b, "period_count": 2}])
        blk = self.block(doc)
        self.assertEqual(blk["period_count"], 2)
        self.assertEqual(sorted(blk["rows"][0]["periods"]), ["1", "2"])
        self.assertEqual(blk["rows"][0]["periods"]["1"]["value"], "81")
        ev = [e for e in self.audit(doc["id"]) if e["type"] == "block_period_count_changed"][-1]
        self.assertEqual(ev["before"]["period_count"], 4)
        self.assertEqual(ev["after"]["period_count"], 2)

    def test_unchanged_or_unknown_block_rejected(self):
        doc, b, _ = self._with_row()
        self.patch_(doc["id"], doc["version"],
                    [{"action": "set_period_count", "block_id": b, "period_count": 4}], expect=422)
        self.patch_(doc["id"], doc["version"],
                    [{"action": "set_period_count", "block_id": "blk_nope", "period_count": 2}], expect=422)


class TestManualCompletionAndApproval(H3Base):
    def test_empty_manual_table_completed_and_approved(self):
        rec = self.create()
        b = self.block(rec)["block_id"]
        doc = self.patch_(rec["id"], 1, [{"action": "set_period_count", "block_id": b, "period_count": 2},
                                         {"action": "add_row", "block_id": b},
                                         {"action": "add_row", "block_id": b}])
        rows = [r["row_id"] for r in self.block(doc)["rows"]]
        base = f"academic_blocks.{b}"
        ch = [{"action": "set", "path": "student.surname", "value": "REYES"},
              {"action": "set", "path": "student.given_name", "value": "ANA"},
              {"action": "set", "path": f"{base}.school_year", "value": "1989-1990"},
              {"action": "set", "path": f"{base}.grade_level", "value": "First Year"}]
        for i, r in enumerate(rows):
            ch += [{"action": "set", "path": f"{base}.rows.{r}.subject", "value": ["ENGLISH", "SCIENCE"][i]},
                   {"action": "set", "path": f"{base}.rows.{r}.periods.1", "value": "85"},
                   {"action": "set", "path": f"{base}.rows.{r}.periods.2", "value": "87"},
                   {"action": "set", "path": f"{base}.rows.{r}.final_rating", "value": "86"}]
        doc = self.patch_(doc["id"], doc["version"], ch)
        # every remaining problem is a path the UI renders (no hidden leaves)
        rest = [p["path"] for p in doc["approval_check"]]
        for p in rest:
            self.assertTrue(p.startswith(("student.", "school.", "general_average", f"{base}.")), p)
        doc = self.patch_(doc["id"], doc["version"], [
            {"action": "confirm_blank", "path": p, "note": "Blank in source: not on this form"} for p in rest])
        self.assertEqual(doc["approval_check"], [])
        r = self.client.post(f"/api/form137/records/{doc['id']}/approve", json={"version": doc["version"]},
                             headers=self.h(REGISTRAR))
        self.assertEqual(r.status_code, 200, r.get_json())
        out = r.get_json()
        self.assertEqual(out["status"], "approved")
        self.assertFalse(out["permissions"]["can_edit"])
        # approved record is read-only for structural actions too
        self.patch_(doc["id"], out["version"], [{"action": "add_row", "block_id": b}], expect=409)

    def test_unverified_grade_and_row_without_subject_block_approval(self):
        rec = self.create()
        b = self.block(rec)["block_id"]
        doc = self.patch_(rec["id"], 1, [{"action": "add_row", "block_id": b}])
        r = self.block(doc)["rows"][0]["row_id"]
        paths = [p["path"] for p in doc["approval_check"]]
        self.assertIn(f"academic_blocks.{b}.rows.{r}.subject", paths)
        self.assertIn(f"academic_blocks.{b}.rows.{r}.units", paths)
        self.assertIn(f"academic_blocks.{b}.rows.{r}.remarks", paths)
        self.assertIn(f"academic_blocks.{b}.rows.{r}.periods.4", paths)


class TestPermissionHints(H3Base):
    def test_permissions_follow_server_roles(self):
        rec = self.create(who=TEACHER)
        self.assertEqual(rec["permissions"], {"can_edit": True, "can_approve": False, "can_reject": False})
        self.assertTrue(self.get_(rec["id"], who=ADMIN)["permissions"]["can_approve"])
        self.assertTrue(self.get_(rec["id"], who=REGISTRAR)["permissions"]["can_reject"])
        # the hint is not the control: the server still refuses the Teacher
        r = self.client.post(f"/api/form137/records/{rec['id']}/approve", json={"version": 1},
                             headers=self.h(TEACHER))
        self.assertEqual(r.status_code, 403)

    def test_concurrent_structural_edit_conflict(self):
        rec = self.create()
        b = self.block(rec)["block_id"]
        self.patch_(rec["id"], 1, [{"action": "add_row", "block_id": b}], who=ADMIN)
        err = self.patch_(rec["id"], 1, [{"action": "add_row", "block_id": b}], expect=409)
        self.assertEqual(err["detail"]["current_version"], 2)
        self.assertEqual(len(self.block(self.get_(rec["id"]))["rows"]), 1, "stale write applied nothing")


if __name__ == "__main__":
    unittest.main()
