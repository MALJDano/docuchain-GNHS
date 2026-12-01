/*
 * Mapping between the H1 verified record (server) and ReviewPage.
 * Pure functions, no React, no network - unit-tested with `node --test`
 * (recordMapping.test.mjs).
 *
 * H3: everything is addressed by the server's RECORD PATH, which uses stable
 * ids, never display positions:
 *   student.surname | school.name | general_average
 *   academic_blocks.<block_id>.school_year
 *   academic_blocks.<block_id>.rows.<row_id>.subject | .units | .remarks | .final_rating
 *   academic_blocks.<block_id>.rows.<row_id>.periods.<n>
 *
 * View:  { fields: {recordPath: FieldValue}, blocks: [{block_id, period_count, rows: [{row_id}]}],
 *          order: [recordPath...] }   (no duplicated values; the record is the only data)
 * Edits: { recordPath: string }      (unsaved local input; survives row/block moves)
 */

export const STUDENT_FIELDS = [
  ["surname", "Surname"],
  ["given_name", "Given Name"],
  ["middle_name", "Middle Name"],
  ["lrn", "LRN"],
  ["date_of_birth", "Date of Birth"],
  ["place_of_birth", "Place of Birth"],
  ["sex", "Sex"],
];
export const SCHOOL_FIELDS = [
  ["name", "School Name"],
  ["school_id", "School ID"],
  ["division", "Division"],
  ["district", "District"],
];
// grade_level is the block's "Classified as" year level (path name kept for
// stored records). Curriculum Year is a separate field on every subject entry.
export const BLOCK_FIELDS = [
  ["grade_level", "Classified as (Year Level)"],
  ["school_year", "School Year / Session Date"],
  ["school", "School"],
  ["session_type", "Session Type"],
  ["general_average", "General Average"],
];
export const ALLOWED_PERIOD_COUNTS = [0, 2, 3, 4, 6];

export const SESSION_TYPES = [
  ["regular", "Regular academic year"],
  ["summer", "Summer session"],
  ["remedial", "Remedial session"],
  ["other", "Other (describe)"],
];
/** Display label for a stored session type ("other: Night class" -> "Night class"). */
export function sessionLabel(value) {
  if (!value) return "Session type not set";
  const hit = SESSION_TYPES.find(([k]) => k === value);
  if (hit) return hit[1];
  return String(value).startsWith("other:") ? String(value).slice(6).trim() : String(value);
}

/*
 * Subject entry columns. The five required presentation fields come first:
 * Curriculum Year (from the block), Subject, CS AVE., Action Taken, Credits
 * Earned. Other columns found on the source are kept (never discarded).
 */
export const ENTRY_COLUMNS = [
  ["curriculum_year", "Curriculum Year"],
  ["subject", "Subject"],
  ["cs_ave", "CS AVE."],
  ["action_taken", "Action Taken"],
  ["credits_earned", "Credits Earned"],
];
export function otherColumns(periodCount) {
  return [
    ...periodLabels(periodCount).map((label, i) => [`periods.${i + 1}`, label]),
    ["final_rating", "Final Rating"],
    ["units", "Units"],
    ["remarks", "Remarks"],
  ];
}

const ORD = ["1st", "2nd", "3rd", "4th", "5th", "6th"];
/** Column headers for a block's grading periods (2 = semesters, 3 = terms, 4 = quarters). */
export function periodLabels(periodCount) {
  const unit = { 2: "Semester", 3: "Term", 4: "Quarter" }[periodCount] || "Grading";
  return Array.from({ length: periodCount }, (_, i) => `${ORD[i]} ${unit}`);
}

/** Every row column, in display order, for a block. */
export function rowColumns(periodCount) {
  return [...ENTRY_COLUMNS, ...otherColumns(periodCount)];
}

export const LABELS = Object.fromEntries([
  ...STUDENT_FIELDS.map(([k, l]) => [`student.${k}`, l]),
  ...SCHOOL_FIELDS.map(([k, l]) => [`school.${k}`, l]),
  ["general_average", "General Average"],
]);

export const blockPath = (blockId) => `academic_blocks.${blockId}`;
export const rowPath = (blockId, rowId) => `academic_blocks.${blockId}.rows.${rowId}`;

/** Server record document -> view (paths and structure only). */
export function recordToView(doc) {
  const rec = doc?.record || {};
  const fields = {};
  const order = [];
  const put = (path, fv) => {
    if (fv && typeof fv === "object" && "origin" in fv) {
      fields[path] = fv;
      order.push(path);
    }
  };
  for (const sec of ["student", "school"]) {
    for (const [k, v] of Object.entries(rec[sec] || {})) put(`${sec}.${k}`, v);
  }
  const blocks = (rec.academic_blocks || []).map((blk) => {
    const b = blockPath(blk.block_id);
    for (const [k] of BLOCK_FIELDS) put(`${b}.${k}`, blk[k]);
    const rows = (blk.rows || []).map((row) => {
      const r = `${b}.rows.${row.row_id}`;
      for (const [k] of ENTRY_COLUMNS) put(`${r}.${k}`, row[k]);
      Object.keys(row.periods || {})
        .sort((x, y) => Number(x) - Number(y))
        .forEach((n) => put(`${r}.periods.${n}`, row.periods[n]));
      for (const k of ["final_rating", "units", "remarks"]) put(`${r}.${k}`, row[k]);
      return { row_id: row.row_id, ocr_readings: row.ocr_readings || [] };
    });
    return { block_id: blk.block_id, period_count: blk.period_count, rows, placements: blk.placements || [] };
  });
  put("general_average", rec.general_average);
  return { fields, blocks, order, documents: rec.source_documents || [] };
}

const norm = (v) => (v == null ? "" : String(v).trim());

/** The server's display value for a path ("" when there is none). */
export const serverValue = (view, path) => norm(view?.fields?.[path]?.value);

/** Displayed value: the unsaved local edit if any, else the server value. */
export const valueOf = (view, edits, path) =>
  edits && Object.prototype.hasOwnProperty.call(edits, path) ? edits[path] : serverValue(view, path);

/** Drop edits for paths that no longer exist or equal the server value. */
export function pruneEdits(view, edits) {
  const out = {};
  for (const [path, v] of Object.entries(edits || {})) {
    if (view.fields[path] && norm(v) !== serverValue(view, path)) out[path] = v;
  }
  return out;
}

/**
 * Edits -> H1 change actions, in record order. A non-empty changed value is
 * `set`; a value cleared by the user is `unresolve` (never an invented value).
 */
export function diffToChanges(view, edits) {
  const changes = [];
  for (const path of view.order) {
    if (!edits || !Object.prototype.hasOwnProperty.call(edits, path)) continue;
    const after = norm(edits[path]);
    if (after === serverValue(view, path)) continue;
    changes.push(after ? { action: "set", path, value: after } : { action: "unresolve", path });
  }
  return changes;
}

const sig = (fv) => (fv ? `${fv.origin}|${norm(fv.value)}|${fv.verified ? 1 : 0}|${fv.note || ""}` : "∅");

/**
 * After a 409: keep this user's unsaved edits on top of the newer server
 * record. A path is a CONFLICT when the other user changed it too (value,
 * origin, confirmation or note) and the two results differ; it must be
 * resolved explicitly (resolveConflict) before saving. Edits to rows or
 * blocks the other user removed are dropped and reported.
 */
export function rebase(oldView, newView, edits) {
  const next = {};
  const conflicts = [];
  const dropped = [];
  for (const [path, mine] of Object.entries(edits || {})) {
    if (norm(mine) === serverValue(oldView, path)) continue; // not an edit
    if (!newView.fields[path]) {
      dropped.push(path); // row or block removed by the other user
      continue;
    }
    if (norm(mine) === serverValue(newView, path)) continue; // both arrived at the same value
    next[path] = mine;
    if (sig(oldView.fields[path]) !== sig(newView.fields[path])) {
      conflicts.push({
        path,
        mine: norm(mine),
        theirs: serverValue(newView, path),
        theirsOrigin: newView.fields[path].origin,
      });
    }
  }
  return { edits: next, conflicts, dropped };
}

/** Explicit conflict resolution: "mine" keeps the local edit, "theirs" discards it. */
export function resolveConflict(edits, conflicts, path, choice) {
  const nextEdits = { ...edits };
  if (choice === "theirs") delete nextEdits[path];
  return { edits: nextEdits, conflicts: conflicts.filter((c) => c.path !== path) };
}

/** DOM id for the element that displays a record path. */
export const domIdFor = (path) => `rp-${String(path).replace(/[^A-Za-z0-9_-]/g, "-")}`;

/** Where a server problem path is shown: the field itself, else its row, block or the table. */
export function jumpTargets(path) {
  const ids = [domIdFor(path)];
  const m = String(path).match(/^academic_blocks\.([^.]+)(?:\.rows\.([^.]+))?/);
  if (m && m[2]) ids.push(domIdFor(rowPath(m[1], m[2])));
  if (m) ids.push(domIdFor(blockPath(m[1])));
  ids.push("field-grades-subjects-table");
  return ids;
}

/** Human label for a server path (positions and subject names; never grade values). */
export function labelFor(view, path) {
  if (LABELS[path]) return LABELS[path];
  if (path === "academic_blocks") return "Academic year blocks";
  const m = String(path).match(/^academic_blocks\.([^.]+)(?:\.rows\.([^.]+))?\.(.+)$/);
  if (!m || !view) return String(path).split(".").pop().replace(/_/g, " ");
  const bi = view.blocks.findIndex((b) => b.block_id === m[1]);
  const blk = view.blocks[bi];
  const session = serverValue(view, `${blockPath(m[1])}.session_type`);
  const yearLabel = `Block ${bi + 1}${session ? ` (${sessionLabel(session)})` : ""}`;
  if (!m[2]) {
    const col = BLOCK_FIELDS.find(([k]) => k === m[3]);
    return `${yearLabel}: ${col ? col[1] : m[3]}`;
  }
  const ri = blk ? blk.rows.findIndex((r) => r.row_id === m[2]) : -1;
  const subj = serverValue(view, `${rowPath(m[1], m[2])}.subject`);
  const col = blk ? rowColumns(blk.period_count).find(([k]) => k === m[3]) : null;
  return `${yearLabel}, row ${ri + 1}${subj ? ` (${subj})` : ""}: ${col ? col[1] : m[3]}`;
}

/** True when a block or row holds anything a person or OCR put there. */
export function hasContent(view, prefix) {
  return Object.entries(view.fields).some(
    ([p, fv]) =>
      p.startsWith(`${prefix}.`) &&
      (norm(fv.value) !== "" || fv.origin !== "unresolved" || fv.note || fv.machine),
  );
}

/*
 * Why a field has no transcribed value. Kept distinct: an unreadable cell is
 * never "blank", and "not on this form" is not "unavailable from the source".
 */
export const BLANK_REASONS = [
  ["blank", "Blank in source", "The field is on the paper but empty", "blank"],
  ["unreadable", "Unreadable writing", "Something is written, but it cannot be read", "unreadable"],
  ["not_on_form", "Not present on this form", "This form has no such field or column", "not on form"],
  ["source_unavailable", "Unavailable from the supplied source",
    "Damaged, cut off, or the page was not supplied", "unavailable"],
];
export function blankReasonOf(fs) {
  if (!fs || fs.origin !== "confirmed_blank") return null;
  if (fs.blank_reason) return fs.blank_reason;
  // records documented before reasons existed: only the note prefix tells
  return /^Unavailable in source/i.test(fs.note || "") ? "source_unavailable" : "blank";
}
export const blankReasonLabel = (reason, short = false) => {
  const hit = BLANK_REASONS.find(([k]) => k === reason);
  return hit ? (short ? hit[3] : hit[1]) : "";
};

/** Where an OCR value was read: always explicit, "unknown" when the template does not say. */
export function describeSourceColumn(sc) {
  if (!sc) return "Source column unknown";
  const where = [
    sc.index != null ? `grid column ${sc.index}` : null,
    sc.row_index != null ? `table row ${sc.row_index + 1}` : null,
  ].filter(Boolean).join(", ");
  const meaning = sc.semantic
    ? `printed column: ${sc.label || sc.semantic}`
    : "printed column not identified by the template";
  return `${meaning}${where ? ` (${where})` : ""}`;
}

/** Field status shown in the UI, derived only from server state. */
export function fieldStatus(fs) {
  if (!fs) return { needsReview: false, confirmed: false };
  const machine = fs.machine || {};
  const suggestion = [machine.provisional_value, machine.published_value].find(
    (v) => v != null && v !== "" && typeof v !== "object",
  );
  const alternative =
    machine.suggested_value != null && typeof machine.suggested_value !== "object" &&
    String(machine.suggested_value) !== (suggestion != null ? String(suggestion) : null)
      ? String(machine.suggested_value)
      : null;
  return {
    origin: fs.origin,
    alternative, // e.g. a subject-list match: shown as a hint, never adopted automatically
    needsReview: fs.origin === "unresolved" || (fs.origin === "automatic" && !fs.verified),
    confirmed: Boolean(fs.verified),
    suggestion: suggestion != null ? String(suggestion) : null,
    confidence: machine.confidence ?? null,
    reason: machine.reason || null,
    note: fs.note || null,
    verifiedBy: fs.verified_by || null,
    blankReason: blankReasonOf(fs),
    sourceColumn: machine.source_column || null,
    assignedFromReading: machine.assigned_from_reading || null,
  };
}

/**
 * A cell may be bulk-documented as blank only when it is unresolved and the
 * machine saw NOTHING there: no evidence at all, or evidence that says the
 * area had no ink. An unreadable cell (ink present, no usable reading) is
 * never treated as blank.
 */
export function isEmptyInSource(fs) {
  if (!fs || fs.origin !== "unresolved" || norm(fs.value)) return false;
  const m = fs.machine;
  if (!m) return true;
  const hasReading = [m.provisional_value, m.published_value, m.suggested_value, m.raw].some(
    (v) => v != null && v !== "" && typeof v !== "object",
  );
  if (hasReading) return false;
  return m.extraction_status === "blank" || m.validation_status === "empty";
}

/**
 * Source evidence for a field. A highlight box is returned only when the
 * region is in normalized IMAGE coordinates ({x, y, w, h} in 0..1 and
 * coord_space "image_normalized"); template-frame crop geometry needs the
 * registration transform (H4) and is reported as "recorded, not mappable".
 */
export function evidenceOf(fs) {
  const m = fs?.machine;
  if (!m) return { kind: "none" };
  const reg = m.source_region;
  const box =
    reg && reg.coord_space === "image_normalized" &&
    ["x", "y", "w", "h"].every((k) => typeof reg[k] === "number" && reg[k] >= 0 && reg[k] <= 1)
      ? { x: reg.x, y: reg.y, w: reg.w, h: reg.h, page: reg.page ?? null }
      : null;
  return {
    kind: box ? "box" : reg ? "unmapped" : "reading_only",
    box,
    reading: fieldStatus(fs).suggestion ?? (m.value != null ? String(m.value) : null),
    confidence: m.confidence ?? null,
    method: m.method || null,
    column: describeSourceColumn(m.source_column),
  };
}

export const ORIGIN_LABELS = {
  automatic: "OCR",
  manual_correction: "Corrected",
  manual_entry: "Manual entry",
  confirmed_blank: "Blank in source",
  unresolved: "Unresolved",
};

/** Map an API error (api.client rejection) to a user message and kind. */
export function describeApiError(err, action = "save") {
  const status = err?.status;
  const msg = err?.data?.message || err?.message || "Something went wrong";
  if (err?.kind === "config") return { kind: "config", text: msg };
  if (status === 401) return { kind: "auth", text: "Your session has expired. Please log in again." };
  if (status === 403) return { kind: "forbidden", text: `You are not allowed to ${action} this record.` };
  if (status === 404) return { kind: "missing", text: "Record not found, or you do not have access to it." };
  if (status === 409)
    return {
      kind: "conflict",
      text: msg,
      currentVersion: err?.data?.detail?.current_version,
      status: err?.data?.detail?.status,
    };
  if (status === 422) {
    const expired = /expired/i.test(msg);
    return { kind: expired ? "expired" : "validation", text: msg, problems: err?.data?.detail?.problems || [] };
  }
  if (!status) return { kind: "network", text: "The server could not be reached. Your changes were not saved." };
  return { kind: "error", text: msg };
}
