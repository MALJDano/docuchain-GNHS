// node --test src/features/document-digitization/lib/recordMapping.test.mjs
// Synthetic records only.
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  BLANK_REASONS,
  ENTRY_COLUMNS,
  blankReasonLabel,
  describeSourceColumn,
  describeApiError,
  evidenceOf,
  otherColumns,
  sessionLabel,
  diffToChanges,
  domIdFor,
  fieldStatus,
  hasContent,
  isEmptyInSource,
  jumpTargets,
  labelFor,
  periodLabels,
  pruneEdits,
  rebase,
  recordToView,
  resolveConflict,
  rowColumns,
  valueOf,
} from "./recordMapping.js";

const fv = (value = null, origin = "unresolved", extra = {}) => ({
  value, origin, verified: false, verified_by: null, verified_at: null, note: null, machine: null, ...extra,
});

const row = (id, pc, over = {}) => ({
  row_id: id, curriculum_year: fv(), subject: fv(), cs_ave: fv(), action_taken: fv(), credits_earned: fv(),
  final_rating: fv(), units: fv(), remarks: fv(),
  periods: Object.fromEntries(Array.from({ length: pc }, (_, i) => [String(i + 1), fv()])),
  ...over,
});
const block = (id, pc, rows = [], over = {}) => ({
  block_id: id, period_count: pc, grade_level: fv(), school_year: fv(), school: fv(), session_type: fv(),
  general_average: fv(), source: null,
  rows, ...over,
});
const doc = (blocks, over = {}) => ({
  id: "rec1", version: 3, status: "draft",
  record: {
    student: {
      surname: fv("REYES", "automatic", { machine: { published_value: "REYES", confidence: 91 } }),
      given_name: fv(null, "unresolved", { machine: { provisional_value: "ANA", reason: "flagged" } }),
      middle_name: fv(), lrn: fv(null, "confirmed_blank", { verified: true, note: "pre-2011" }),
      date_of_birth: fv(), place_of_birth: fv(), sex: fv(),
    },
    school: { name: fv("SAMPLE NHS", "manual_entry", { verified: true }), school_id: fv(), division: fv(), district: fv() },
    general_average: fv(),
    academic_blocks: blocks,
  },
  ...over,
});

const R = (b, r, leaf) => `academic_blocks.${b}.rows.${r}.${leaf}`;

test("period labels and columns for 2, 3, 4 and 6 periods", () => {
  assert.deepEqual(periodLabels(2), ["1st Semester", "2nd Semester"]);
  assert.deepEqual(periodLabels(3), ["1st Term", "2nd Term", "3rd Term"]);
  assert.equal(periodLabels(4)[3], "4th Quarter");
  assert.equal(periodLabels(6).length, 6);
  for (const pc of [0, 2, 3, 4, 6]) {
    const cols = rowColumns(pc).map(([k]) => k);
    assert.equal(cols.length, pc + 8);
    assert.deepEqual(cols.slice(0, 5), ["curriculum_year", "subject", "cs_ave", "action_taken", "credits_earned"]);
    assert.deepEqual(cols.slice(-3), ["final_rating", "units", "remarks"]);
    if (pc) assert.equal(cols[4 + pc], `periods.${pc}`);
  }
  assert.deepEqual(periodLabels(0), []);
});

test("record -> view covers every leaf of every block (multi-block, 2/3/4/6 periods)", () => {
  const d = doc([
    block("b1", 4, [row("r1", 4)]), block("b2", 2, [row("r2", 2)]),
    block("b3", 3, [row("r3", 3)]), block("b4", 6, [row("r4", 6), row("r5", 6)]),
  ]);
  const v = recordToView(d);
  assert.deepEqual(v.blocks.map((b) => b.period_count), [4, 2, 3, 6]);
  assert.deepEqual(v.blocks[3].rows.map((r) => r.row_id), ["r4", "r5"]);
  for (const p of [R("b4", "r5", "periods.6"), R("b2", "r2", "units"), R("b3", "r3", "remarks"),
    "academic_blocks.b2.school", "school.division", "school.district"]) {
    assert.ok(v.fields[p], p);
  }
  // 7 student + 4 school + 1 general + 4 blocks * 5 block fields + rows (8 fixed + periods each)
  const rowsLeaves = (8 + 4) + (8 + 2) + (8 + 3) + 2 * (8 + 6);
  assert.equal(v.order.length, 7 + 4 + 1 + 20 + rowsLeaves);
  assert.equal(new Set(v.order).size, v.order.length, "no duplicated paths");
});

test("edits are keyed by stable ids and survive removal of an earlier row", () => {
  const before = recordToView(doc([block("b1", 4, [row("r1", 4), row("r2", 4), row("r3", 4)])]));
  let edits = { [R("b1", "r3", "subject")]: "MATH", [R("b1", "r2", "periods.1")]: "80" };
  // the server removed r2 (e.g. this user's own remove_row while editing)
  const after = recordToView(doc([block("b1", 4, [row("r1", 4), row("r3", 4)])]));
  edits = pruneEdits(after, edits);
  assert.deepEqual(edits, { [R("b1", "r3", "subject")]: "MATH" });
  assert.equal(valueOf(after, edits, R("b1", "r3", "subject")), "MATH");
  assert.deepEqual(diffToChanges(after, edits), [{ action: "set", path: R("b1", "r3", "subject"), value: "MATH" }]);
  assert.ok(before.fields[R("b1", "r2", "periods.1")]);
});

test("manual completion of an empty table -> set changes, cleared -> unresolve, unchanged -> nothing", () => {
  const d = doc([block("b1", 2, [row("r1", 2, { final_rating: fv("88", "manual_entry") })])]);
  const v = recordToView(d);
  const edits = {
    [R("b1", "r1", "subject")]: " ENGLISH ",
    [R("b1", "r1", "periods.1")]: "85",
    [R("b1", "r1", "cs_ave")]: "84",
    [R("b1", "r1", "periods.2")]: "",
    [R("b1", "r1", "units")]: "1.0",
    [R("b1", "r1", "remarks")]: "PASSED",
    [R("b1", "r1", "final_rating")]: "",
    "student.surname": "REYES",
  };
  assert.deepEqual(diffToChanges(v, edits), [
    { action: "set", path: R("b1", "r1", "subject"), value: "ENGLISH" },
    { action: "set", path: R("b1", "r1", "cs_ave"), value: "84" },
    { action: "set", path: R("b1", "r1", "periods.1"), value: "85" },
    { action: "unresolve", path: R("b1", "r1", "final_rating") },
    { action: "set", path: R("b1", "r1", "units"), value: "1.0" },
    { action: "set", path: R("b1", "r1", "remarks"), value: "PASSED" },
  ]);
});

test("status derives from server state; OCR evidence is a suggestion, never a value", () => {
  const v = recordToView(doc([]));
  const given = fieldStatus(v.fields["student.given_name"]);
  assert.equal(given.needsReview, true);
  assert.equal(given.suggestion, "ANA");
  assert.equal(valueOf(v, {}, "student.given_name"), "");
  assert.equal(fieldStatus(v.fields["student.lrn"]).confirmed, true);
  assert.equal(fieldStatus(v.fields["student.surname"]).needsReview, true);
});

test("unreadable is never bulk-blank; only cells the machine saw as empty", () => {
  assert.equal(isEmptyInSource(fv()), true);
  assert.equal(isEmptyInSource(fv(null, "unresolved", { machine: { extraction_status: "blank" } })), true);
  assert.equal(isEmptyInSource(fv(null, "unresolved", { machine: { extraction_status: "unreadable" } })), false);
  assert.equal(isEmptyInSource(fv(null, "unresolved", { machine: { provisional_value: "8?" } })), false);
  assert.equal(isEmptyInSource(fv(null, "unresolved", { machine: { raw: "~" , validation_status: "empty" } })), false);
  assert.equal(isEmptyInSource(fv("85", "manual_entry")), false);
});

test("rebase: other user's changes kept, overlaps reported for explicit resolution", () => {
  const base = doc([block("b1", 4, [row("r1", 4), row("r2", 4)])]);
  const old = recordToView(base);
  const newer = JSON.parse(JSON.stringify(base));
  const b = newer.record.academic_blocks[0];
  b.rows[0].subject = fv("ENGLISH", "manual_entry", { verified: true }); // both edited
  b.rows[0].periods["1"] = fv("90", "manual_entry", { verified: true }); // only they edited
  b.rows[0].units = fv(null, "confirmed_blank", { verified: true, note: "blank" }); // they documented blank
  b.rows.splice(1, 1); // they removed r2
  const nv = recordToView(newer);
  const edits = {
    [R("b1", "r1", "subject")]: "FILIPINO",
    [R("b1", "r1", "units")]: "1",
    [R("b1", "r1", "periods.2")]: "88",
    [R("b1", "r2", "subject")]: "MATH",
  };
  const out = rebase(old, nv, edits);
  assert.deepEqual(out.conflicts.map((c) => c.path).sort(), [R("b1", "r1", "subject"), R("b1", "r1", "units")].sort());
  const subj = out.conflicts.find((c) => c.path.endsWith("subject"));
  assert.equal(subj.mine, "FILIPINO");
  assert.equal(subj.theirs, "ENGLISH");
  assert.deepEqual(out.dropped, [R("b1", "r2", "subject")]);
  assert.equal(valueOf(nv, out.edits, R("b1", "r1", "periods.1")), "90", "their value kept");
  assert.equal(out.edits[R("b1", "r1", "periods.2")], "88", "my non-overlapping edit kept");
  // explicit resolution
  let s = resolveConflict(out.edits, out.conflicts, R("b1", "r1", "subject"), "theirs");
  assert.equal(valueOf(nv, s.edits, R("b1", "r1", "subject")), "ENGLISH");
  s = resolveConflict(s.edits, s.conflicts, R("b1", "r1", "units"), "mine");
  assert.equal(s.conflicts.length, 0);
  assert.deepEqual(diffToChanges(nv, s.edits).map((c) => c.path).sort(),
    [R("b1", "r1", "periods.2"), R("b1", "r1", "units")].sort());
});

test("jump targets and labels address block, row and cell (no grade values)", () => {
  const d = doc([block("b1", 4), block("b2", 2, [row("r1", 2), row("r9", 2, { subject: fv("SCIENCE", "automatic"),
    periods: { 1: fv("77", "automatic"), 2: fv() } })])]);
  const v = recordToView(d);
  const p = R("b2", "r9", "periods.2");
  assert.deepEqual(jumpTargets(p), [domIdFor(p), domIdFor("academic_blocks.b2.rows.r9"),
    domIdFor("academic_blocks.b2"), "field-grades-subjects-table"]);
  assert.equal(labelFor(v, p), "Block 2, row 2 (SCIENCE): 2nd Semester");
  assert.equal(labelFor(v, "academic_blocks.b1.school_year"), "Block 1: School Year / Session Date");
  assert.equal(labelFor(v, R("b2", "r9", "cs_ave")), "Block 2, row 2 (SCIENCE): CS AVE.");
  assert.equal(labelFor(v, "school.district"), "District");
  assert.ok(!labelFor(v, R("b2", "r9", "periods.1")).includes("77"));
  assert.match(domIdFor(p), /^[A-Za-z0-9_-]+$/);
});

test("hasContent detects populated blocks/rows (removal needs confirmation)", () => {
  const v = recordToView(doc([block("b1", 4, [row("r1", 4)]),
    block("b2", 4, [row("r2", 4, { remarks: fv(null, "confirmed_blank", { note: "x" }) })])]));
  assert.equal(hasContent(v, "academic_blocks.b1"), false);
  assert.equal(hasContent(v, "academic_blocks.b2"), true);
  assert.equal(hasContent(v, "academic_blocks.b2.rows.r2"), true);
});

test("api errors are classified, never shown as success", () => {
  assert.equal(describeApiError({ status: 409, data: { detail: { current_version: 5 } } }).currentVersion, 5);
  assert.equal(describeApiError({ status: 422, data: { message: "Extraction receipt has expired" } }).kind, "expired");
  const p = describeApiError({ status: 422, data: { message: "x", detail: { problems: [{ path: "a" }] } } });
  assert.equal(p.problems.length, 1);
  assert.equal(describeApiError({ status: 403 }).kind, "forbidden");
  assert.equal(describeApiError({}).kind, "network");
  assert.equal(describeApiError({ kind: "config", message: "no API" }).kind, "config");
});

test("regular and summer blocks keep separate entries, labelled by session", () => {
  const d = doc([
    block("reg", 4, [row("m1", 4, { subject: fv("Mathematics II", "manual_entry"), cs_ave: fv("72", "manual_entry"),
      action_taken: fv("Failed", "manual_entry") })], { session_type: fv("regular", "manual_entry", { verified: true }) }),
    block("sum", 0, [row("m2", 0, { subject: fv("Mathematics II", "manual_entry"), cs_ave: fv("80", "manual_entry"),
      action_taken: fv("Passed", "manual_entry") })], { session_type: fv("summer", "manual_entry", { verified: true }) }),
  ]);
  const v = recordToView(d);
  assert.equal(valueOf(v, {}, R("reg", "m1", "cs_ave")), "72");
  assert.equal(valueOf(v, {}, R("sum", "m2", "cs_ave")), "80");
  assert.equal(labelFor(v, R("sum", "m2", "action_taken")), "Block 2 (Summer session), row 1 (Mathematics II): Action Taken");
  assert.equal(sessionLabel("other: Night class"), "Night class");
  assert.equal(sessionLabel(null), "Session type not set");
  assert.deepEqual(ENTRY_COLUMNS.map(([k]) => k), ["curriculum_year", "subject", "cs_ave", "action_taken", "credits_earned"]);
  assert.deepEqual(otherColumns(0).map(([k]) => k), ["final_rating", "units", "remarks"]);
});

test("source evidence: highlight only for image-space regions, otherwise stated", () => {
  assert.equal(evidenceOf(fv()).kind, "none");
  assert.equal(evidenceOf(fv(null, "unresolved", { machine: { provisional_value: "85" } })).kind, "reading_only");
  assert.equal(evidenceOf(fv(null, "unresolved", { machine: { source_region: { x1: 10, y1: 4 } } })).kind, "unmapped");
  const e = evidenceOf(fv(null, "unresolved", { machine: { provisional_value: "85",
    source_region: { coord_space: "image_normalized", x: 0.1, y: 0.2, w: 0.05, h: 0.02 } } }));
  assert.equal(e.kind, "box");
  assert.equal(e.box.w, 0.05);
  assert.equal(e.reading, "85");
});

test("subject-list match is an alternative hint, never the reading", () => {
  const st = fieldStatus(fv(null, "unresolved", { machine: { provisional_value: "MATHEMETICS", suggested_value: "MATHEMATICS" } }));
  assert.equal(st.suggestion, "MATHEMETICS");
  assert.equal(st.alternative, "MATHEMATICS");
});

test("approved records created before the update render without the new fields", () => {
  const old = doc([{ block_id: "b1", period_count: 4, grade_level: fv(), school_year: fv(), school: fv(),
    general_average: fv(), rows: [{ row_id: "r1", subject: fv("ENGLISH", "manual_entry"), final_rating: fv(),
      units: fv(), remarks: fv(), periods: { 1: fv(), 2: fv(), 3: fv(), 4: fv() } }] }], { status: "approved" });
  const v = recordToView(old);
  assert.equal(v.fields[R("b1", "r1", "cs_ave")], undefined);
  assert.equal(valueOf(v, {}, R("b1", "r1", "subject")), "ENGLISH");
});

test("curriculum year is a per-row cell, independent of the block's Classified as", () => {
  const d = doc([block("b1", 4, [
    row("r1", 4, { curriculum_year: fv("II", "manual_entry") }),
    row("r2", 4, { curriculum_year: fv("I", "manual_entry") }),
  ], { grade_level: fv("Second Year", "manual_entry") })]);
  const v = recordToView(d);
  assert.equal(valueOf(v, {}, R("b1", "r1", "curriculum_year")), "II");
  assert.equal(valueOf(v, {}, R("b1", "r2", "curriculum_year")), "I");
  assert.equal(labelFor(v, "academic_blocks.b1.grade_level"), "Block 1: Classified as (Year Level)");
  assert.deepEqual(diffToChanges(v, { [R("b1", "r2", "curriculum_year")]: "III" }),
    [{ action: "set", path: R("b1", "r2", "curriculum_year"), value: "III" }]);
});

test("four distinct no-value states; legacy notes still classified", () => {
  assert.deepEqual(BLANK_REASONS.map(([k]) => k), ["blank", "unreadable", "not_on_form", "source_unavailable"]);
  const st = (extra) => fieldStatus(fv(null, "confirmed_blank", extra)).blankReason;
  assert.equal(st({ blank_reason: "unreadable" }), "unreadable");
  assert.equal(st({ note: "Unavailable in source (illegible...): torn" }), "source_unavailable");
  assert.equal(st({ note: "Blank in source: empty" }), "blank");
  assert.equal(fieldStatus(fv("85", "manual_entry")).blankReason, null);
  assert.equal(blankReasonLabel("not_on_form", true), "not on form");
});

test("OCR readings stay visible with their source column; unknown is explicit", () => {
  const rd = { reading_id: "rd1", value: "84", confidence: 61.5, extracted_as: "grade",
    source_column: { extracted_as: "grade", index: 6, label: null, semantic: null, row_index: 0 } };
  const d = doc([block("b1", 4, [row("r1", 4, { ocr_readings: [rd] })])]);
  const v = recordToView(d);
  assert.deepEqual(v.blocks[0].rows[0].ocr_readings, [rd]);
  assert.equal(describeSourceColumn(rd.source_column),
    "printed column not identified by the template (grid column 6, table row 1)");
  assert.equal(describeSourceColumn(null), "Source column unknown");
  assert.equal(describeSourceColumn({ semantic: "final_rating", index: 3, row_index: 2 }),
    "printed column: final_rating (grid column 3, table row 3)");
  const assigned = fv("84", "automatic", { verified: true, machine: { ...rd, assigned_from_reading: "rd1" } });
  assert.equal(fieldStatus(assigned).assignedFromReading, "rd1");
  assert.equal(evidenceOf(assigned).reading, "84");
});

test("documents, pages and block placements are exposed without inventing panels", () => {
  const d = doc([block("b1", 4, [], { placements: [{ document_id: "d1", page_id: "p1", panel_label: null }] }),
    block("b2", 4, [], { placements: [{ document_id: "d1", page_id: "p1", panel_label: "right" }] })]);
  d.record.source_documents = [{ document_id: "d1", label: null, origin: "extraction",
    pages: [{ page_id: "p1", page_number: null }] }];
  const v = recordToView(d);
  assert.equal(v.documents.length, 1);
  assert.equal(v.blocks[0].placements[0].page_id, v.blocks[1].placements[0].page_id, "two panels, one page");
  assert.equal(v.blocks[0].placements[0].panel_label, null);
  assert.deepEqual(recordToView(doc([])).documents, []);
});
