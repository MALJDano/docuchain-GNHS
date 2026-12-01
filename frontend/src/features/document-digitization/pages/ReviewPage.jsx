import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate, useParams, useSearchParams } from "react-router";
import { toast } from "sonner";
import {
  AlertTriangle,
  ArrowLeft,
  Check,
  CheckCircle2,
  Edit3,
  FileText,
  RotateCcw,
  Sparkles,
  X,
  XCircle,
  ZoomIn,
  ZoomOut,
  ShieldAlert,
  Plus,
  Trash2,
} from "lucide-react";

import { Badge } from "@/shared/components/ui/badge";
import { Button } from "@/shared/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/shared/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/shared/components/ui/dialog";
import { Input } from "@/shared/components/ui/input";
import { Separator } from "@/shared/components/ui/separator";

import { useDigitize } from "../hooks/useDigitize";
import { newClientRequestId, recordsApi } from "../hooks/useRecords";
import {
  ALLOWED_PERIOD_COUNTS,
  BLANK_REASONS,
  BLOCK_FIELDS,
  ENTRY_COLUMNS,
  ORIGIN_LABELS,
  SESSION_TYPES,
  SCHOOL_FIELDS,
  STUDENT_FIELDS,
  blankReasonLabel,
  blockPath,
  describeApiError,
  describeSourceColumn,
  diffToChanges,
  domIdFor,
  evidenceOf,
  fieldStatus,
  hasContent,
  isEmptyInSource,
  jumpTargets,
  labelFor,
  otherColumns,
  pruneEdits,
  rebase,
  recordToView,
  resolveConflict,
  rowColumns,
  rowPath,
  serverValue,
  sessionLabel,
  valueOf,
} from "../lib/recordMapping";

// Name fields can never be documented as blank (server policy, H1).
const NON_BLANK_PATHS = ["student.surname", "student.given_name"];

const ReviewPage = () => {
  const navigate = useNavigate();
  const location = useLocation();

  const { file, request } = location.state ?? {};
  const { id: routeRequestId } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const recordIdParam = searchParams.get("record");

  const {
    mutateAsync: digitize,
    reset: resetDigitization,
    isPending: isDigitizing,
  } = useDigitize();

  const hasStartedDigitization = useRef(false);

  const [digitizationStatus, setDigitizationStatus] = useState(
    file || recordIdParam ? "loading" : "missing",
  );

  // H3: unsaved local input keyed by stable record path (never by display index)
  const [edits, setEdits] = useState({});
  const [responseMessage, setResponseMessage] = useState("");
  const [isEditing, setIsEditing] = useState(false);
  const [restoredFields, setRestoredFields] = useState([]);
  const [restorationMode, setRestorationMode] = useState("auto");

  // Interactive verification & original document preview states
  const [safeguardOpen, setSafeguardOpen] = useState(false);

  // H2: persistent server record (H1 API). The server record is the single
  // source of truth for values, origins and verification state.
  const [record, setRecord] = useState(null);
  const [view, setView] = useState(null);
  const [busy, setBusy] = useState(null);
  const [apiError, setApiError] = useState(null);
  // Overlapping concurrent edits awaiting an explicit keep-mine / use-theirs choice
  const [conflicts, setConflicts] = useState([]);
  const [newBlockPeriods, setNewBlockPeriods] = useState(4);
  // Source-to-record workspace: the entry being transcribed, other source columns per block, pan
  const [selectedPath, setSelectedPath] = useState(null);
  const [showOtherCols, setShowOtherCols] = useState({});
  const panRef = useRef(null);
  const panState = useRef(null);
  const [problems, setProblems] = useState([]);
  const [blankDialog, setBlankDialog] = useState(null);
  const [rejectOpen, setRejectOpen] = useState(false);
  const [rejectReason, setRejectReason] = useState("");
  const [lastExtraction, setLastExtraction] = useState(null);
  const creatingRef = useRef(false);
  const manualKeyRef = useRef(newClientRequestId());
  const [zoomLevel, setZoomLevel] = useState(100);
  const [highlightedFieldId, setHighlightedFieldId] = useState(null);
  const [detectedTemplateEra, setDetectedTemplateEra] = useState(null);
  const [backendPreviewUri, setBackendPreviewUri] = useState(null);
  const [blobPreviewFailed, setBlobPreviewFailed] = useState(false);

  const previewUrl = useMemo(() => {
    if (!file) return null;
    try {
      return URL.createObjectURL(file);
    } catch (e) {
      console.warn("Could not create object URL for file:", e);
      return null;
    }
  }, [file]);

  useEffect(() => {
    setBlobPreviewFailed(false);
    return () => {
      if (previewUrl) {
        URL.revokeObjectURL(previewUrl);
      }
    };
  }, [previewUrl]);

  /*
   * H2: adopt a server record as the displayed state. While editing, local
   * edits are kept unless `resetEdits` is set.
   */
  const adoptRecord = (doc, { resetEdits = true } = {}) => {
    const nextView = recordToView(doc);
    setRecord(doc);
    setView(nextView);
    if (resetEdits) {
      setEdits({});
      setConflicts([]);
    } else {
      setEdits((current) => pruneEdits(nextView, current));
      setConflicts((current) => current.filter((c) => nextView.fields[c.path]));
    }
    if (doc?.status !== "draft") setIsEditing(false);
  };

  /*
   * Create (or idempotently re-fetch) the draft. With an extraction, the
   * server-signed receipt is the idempotency key; a manual draft uses a key
   * generated once per page visit, so repeated clicks or retries never make
   * a second draft.
   */
  const createDraft = async (extraction) => {
    if (creatingRef.current) return;
    creatingRef.current = true;
    setBusy("creating");
    setApiError(null);
    try {
      const doc = await recordsApi.create({
        extraction,
        requestId: request?.request_id ?? routeRequestId ?? null,
        clientRequestId: extraction ? null : manualKeyRef.current,
      });
      adoptRecord(doc);
      setSearchParams({ record: doc.id }, { replace: true, state: location.state });
      setDigitizationStatus("success");
    } catch (err) {
      setApiError(describeApiError(err, "create"));
      setDigitizationStatus("draft_error");
    } finally {
      creatingRef.current = false;
      setBusy(null);
    }
  };

  /*
   * Reopen an existing record from the URL (?record=<id>), e.g. after reload.
   */
  useEffect(() => {
    if (!recordIdParam || record?.id === recordIdParam || creatingRef.current) return;
    let cancelled = false;
    setDigitizationStatus("loading");
    recordsApi
      .get(recordIdParam)
      .then((doc) => {
        if (cancelled) return;
        adoptRecord(doc);
        setDigitizationStatus("success");
      })
      .catch((err) => {
        if (cancelled) return;
        setApiError(describeApiError(err, "open"));
        setDigitizationStatus("draft_error");
      });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [recordIdParam]);

  const hasUnsavedChanges = Boolean(
    isEditing && view && diffToChanges(view, edits).length,
  );

  useEffect(() => {
    if (!hasUnsavedChanges) return;
    const warn = (event) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [hasUnsavedChanges]);

  /*
   * Run digitization.
   *
   * This is shared by the initial request and Retry.
   */
  const runDigitization = async (overrideMode = null) => {
    if (!file) return;

    const currentMode = overrideMode || restorationMode;
    setDigitizationStatus("loading");

    try {
      let rawResult;
      try {
        rawResult = await digitize({
          detail: true,
          enable_hwr: true,
          image: file,
          template: request?.template ?? "auto",
          mode: currentMode,
        });
      } catch (primaryErr) {
        console.warn(
          "Primary digitization attempt with HWR failed. Waiting briefly and retrying with resilient OCR pipeline...",
          primaryErr,
        );
        await new Promise((resolve) => setTimeout(resolve, 2000));
        rawResult = await digitize({
          detail: true,
          enable_hwr: false,
          image: file,
          template: request?.template ?? "auto",
          mode: currentMode,
        });
      }

      // The extraction result contains student records; it is deliberately
      // not written to the browser console (agents.md section 13).

      if (!rawResult) {
        throw new Error("The digitization response was empty.");
      }

      const docInfo = rawResult.details?.document || {};
      if (docInfo.template_era) {
        setDetectedTemplateEra(docInfo.template_era);
      }
      if (docInfo.preview_image) {
        setBackendPreviewUri(docInfo.preview_image);
      }

      setRestoredFields(rawResult.restored_fields || []);

      const isRestored = (rawResult.restored_fields || []).length > 0;
      const docStatus = rawResult.document_status;
      const docStatusMessages = {
        blank_document:
          "No content was detected on this page. Nothing was extracted.",
        unknown_template:
          "The Form 137 layout could not be identified. Nothing was extracted; select a template explicitly or enter the record manually.",
        ambiguous_template:
          "The page matched more than one Form 137 layout. Nothing was extracted; select a template explicitly.",
        template_mismatch:
          "The page did not align with the selected template. Every value below is unverified and must be checked against the original.",
        unregistered:
          "The page could not be aligned to a reference. Every value below is unverified and must be checked against the original.",
      };
      setResponseMessage(
        docStatusMessages[docStatus] ||
          (isRestored
            ? `Extracted locally. ${rawResult.restored_fields.length} field(s) were read after restoration filters and require review.`
            : "Extracted locally using multi-engine Form 137 OCR. All values are unverified until confirmed."),
      );
      // H2: persist immediately. The machine extraction (with its
      // server-signed receipt) is stored unchanged on the server; the page
      // then renders the server record.
      setLastExtraction(rawResult);
      await createDraft(rawResult);
    } catch (error) {
      console.error("Digitization failed:", error?.status || "");

      setEdits({});
      setDigitizationStatus("error");
    } finally {
      resetDigitization();
    }
  };

  /*
   * Start digitization once when entering the page.
   */
  useEffect(() => {
    if (!file || recordIdParam) {
      return;
    }

    if (hasStartedDigitization.current) {
      return;
    }

    hasStartedDigitization.current = true;

    runDigitization();
  }, [file]);

  /*
   * Retry the digitization request.
   */
  const handleRetry = async () => {
    if (!file || isDigitizing) return;

    resetDigitization();

    setEdits({});
    setIsEditing(false);
    setDigitizationStatus("loading");

    await runDigitization();
  };

  /*
   * Missing file state.
   */
  if (digitizationStatus === "missing") {
    return (
      <div className="flex min-h-[500px] items-center justify-center">
        <Card className="w-full max-w-md">
          <CardContent className="flex flex-col items-center px-6 py-12 text-center">
            <div className="mb-5 flex size-16 items-center justify-center rounded-full bg-red-100 text-red-700">
              <XCircle className="size-8" />
            </div>

            <h2 className="text-xl font-semibold">Document Not Found</h2>

            <p className="mt-2 max-w-sm text-sm text-muted-foreground">
              The uploaded Form 137 could not be found. Return to the upload
              page, or start a record and enter it manually.
            </p>

            <div className="mt-6 flex gap-3">
              <Button variant="outline" onClick={() => navigate(-1)}>
                Back to Upload
              </Button>
              <Button disabled={busy === "creating"} onClick={() => createDraft(null)}>
                <Edit3 className="mr-2 size-4" />
                {busy === "creating" ? "Creating..." : "Start Manual Record"}
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>
    );
  }

  /*
   * Error state.
   */
  if (digitizationStatus === "error") {
    return (
      <div className="flex min-h-[500px] items-center justify-center">
        <Card className="w-full max-w-md">
          <CardContent className="flex flex-col items-center px-6 py-12 text-center">
            <div className="mb-5 flex size-16 items-center justify-center rounded-full bg-red-100 text-red-700">
              <XCircle className="size-8" />
            </div>

            <h2 className="text-xl font-semibold">Digitization Failed</h2>

            <p className="mt-2 max-w-sm text-sm text-muted-foreground">
              We were unable to extract the information from the uploaded Form
              137. You can retry, or enter the record manually against the
              original document.
            </p>

            <div className="mt-6 flex gap-3">
              <Button
                type="button"
                variant="outline"
                onClick={() => navigate(-1)}
              >
                Back
              </Button>

              <Button type="button" variant="outline" onClick={handleRetry}>
                <RotateCcw className="mr-2 size-4" />
                Retry
              </Button>

              <Button
                type="button"
                disabled={busy === "creating"}
                onClick={() => createDraft(null)}
              >
                <Edit3 className="mr-2 size-4" />
                Enter Manually
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>
    );
  }

  /*
   * Loading state.
   */
  if (digitizationStatus === "loading") {
    return (
      <div className="flex min-h-[500px] items-center justify-center">
        <Card className="w-full max-w-md">
          <CardContent className="flex flex-col items-center px-6 py-12 text-center">
            <div className="mb-5 flex size-16 items-center justify-center rounded-full bg-primary/10">
              <div className="size-8 animate-spin rounded-full border-4 border-primary/20 border-t-primary" />
            </div>

            <h2 className="text-xl font-semibold">
              {busy === "creating"
                ? "Saving Draft Record"
                : recordIdParam && !file
                  ? "Opening Record"
                  : "Digitizing Form 137"}
            </h2>

            <p className="mt-2 max-w-sm text-sm text-muted-foreground">
              Please wait while we process the document and extract the
              student's information.
            </p>

            <div className="mt-6 w-full space-y-3">
              <div className="h-3 w-full animate-pulse rounded bg-muted" />
              <div className="h-3 w-4/5 animate-pulse rounded bg-muted" />
              <div className="h-3 w-3/5 animate-pulse rounded bg-muted" />
            </div>
          </CardContent>
        </Card>
      </div>
    );
  }

  /*
   * The draft could not be created or opened (expired receipt, no access,
   * network). Nothing is shown as saved.
   */
  if (digitizationStatus === "draft_error") {
    const expired = apiError?.kind === "expired";
    return (
      <div className="flex min-h-[500px] items-center justify-center">
        <Card className="w-full max-w-md">
          <CardContent className="flex flex-col items-center px-6 py-12 text-center">
            <div className="mb-5 flex size-16 items-center justify-center rounded-full bg-red-100 text-red-700">
              <XCircle className="size-8" />
            </div>
            <h2 className="text-xl font-semibold">
              {expired ? "Extraction Expired" : "Record Not Saved"}
            </h2>
            <p className="mt-2 max-w-sm text-sm text-muted-foreground">
              {apiError?.text || "The record could not be saved."}
            </p>
            <div className="mt-6 flex flex-wrap justify-center gap-3">
              <Button variant="outline" onClick={() => navigate(-1)}>
                Back
              </Button>
              {lastExtraction && !expired && (
                <Button
                  variant="outline"
                  disabled={busy === "creating"}
                  onClick={() => createDraft(lastExtraction)}
                >
                  <RotateCcw className="mr-2 size-4" />
                  Try Saving Again
                </Button>
              )}
              {file && expired && (
                <Button variant="outline" onClick={handleRetry}>
                  <RotateCcw className="mr-2 size-4" />
                  Extract Again
                </Button>
              )}
              {["expired", "network", "error", "validation"].includes(apiError?.kind) && (
                <Button disabled={busy === "creating"} onClick={() => createDraft(null)}>
                  <Edit3 className="mr-2 size-4" />
                  Enter Manually
                </Button>
              )}
            </div>
          </CardContent>
        </Card>
      </div>
    );
  }

  const isDraft = record?.status === "draft";
  const readOnly = !isDraft;
  const pending = isDraft ? record?.approval_check || [] : [];

  const handleEdit = () => {
    if (readOnly) return;
    setEdits({});
    setConflicts([]);
    setIsEditing(true);
  };

  const handleCancelEdit = () => {
    if (hasUnsavedChanges && !window.confirm("Discard your unsaved changes?")) return;
    setEdits({});
    setConflicts([]);
    setIsEditing(false);
  };

  const handleChange = (path, value) => {
    setEdits((current) => ({ ...current, [path]: value }));
  };

  /*
   * 409: another user saved first. Load their version and keep this user's
   * unsaved edits on top. Paths both users changed are listed as conflicts
   * and must be resolved one by one (keep mine / use theirs) before saving;
   * nothing overwrites the other user's work without that explicit choice.
   */
  const handleConflict = async () => {
    try {
      const latest = await recordsApi.get(record.id);
      if (latest.status !== "draft") {
        adoptRecord(latest);
        setApiError({
          kind: "conflict",
          text: `This record was ${latest.status} by another user. Your unsaved edits were not applied.`,
        });
        return;
      }
      const latestView = recordToView(latest);
      const out = isEditing
        ? rebase(view, latestView, edits)
        : { edits: {}, conflicts: [], dropped: [] };
      setRecord(latest);
      setView(latestView);
      setEdits(out.edits);
      setConflicts(out.conflicts);
      setApiError({
        kind: "conflict",
        text:
          "Someone else saved this record while you were working. Their changes are now shown" +
          (isEditing ? " and your other unsaved edits were kept" : "") +
          (out.conflicts.length
            ? `. ${out.conflicts.length} field(s) were changed by both of you: choose "Keep mine" or "Use theirs" for each before saving.`
            : ". Nothing was saved yet; review and save again.") +
          (out.dropped.length
            ? ` ${out.dropped.length} edit(s) belonged to rows or year blocks the other user removed and were not applied.`
            : ""),
      });
    } catch (err) {
      setApiError(describeApiError(err, "reload"));
    }
  };

  const chooseConflict = (path, choice) => {
    const next = resolveConflict(edits, conflicts, path, choice);
    setEdits(next.edits);
    setConflicts(next.conflicts);
  };

  /*
   * Run one server action. Success is shown only after the server confirms.
   */
  const runAction = async (label, fn, successText) => {
    if (!record || busy) return null;
    setBusy(label);
    setApiError(null);
    try {
      const doc = await fn();
      adoptRecord(doc, { resetEdits: !isEditing || label === "save" });
      if (successText) toast.success(successText);
      return doc;
    } catch (err) {
      const e = describeApiError(err, label);
      if (e.kind === "conflict" && e.currentVersion) {
        await handleConflict();
      } else {
        setApiError(e);
        if (e.problems?.length) {
          setProblems(e.problems);
          setSafeguardOpen(true);
        }
      }
      return null;
    } finally {
      setBusy(null);
    }
  };

  const patchRecord = (label, changes, successText) =>
    runAction(label, () => recordsApi.patch(record.id, record.version, changes), successText);

  const handleSaveChanges = async () => {
    if (conflicts.length) {
      setApiError({
        kind: "conflict",
        text: `Resolve the ${conflicts.length} field(s) changed by another user (Keep mine / Use theirs) before saving.`,
      });
      jumpToRecordPath(conflicts[0].path);
      return;
    }
    const changes = diffToChanges(view, edits);
    if (!changes.length) {
      setIsEditing(false);
      return;
    }
    const doc = await patchRecord("save", changes, `Saved ${changes.length} change(s).`);
    if (doc) {
      setIsEditing(false);
      setConflicts([]);
    }
  };

  /* Confirm one machine value (or accept its flagged suggestion). */
  const handleConfirmField = (path) => {
    if (!view?.fields?.[path]) return;
    patchRecord("confirm", [{ action: "verify", path }], "Field confirmed.");
  };

  /* Document that a field is empty / unavailable in the source (note required). */
  const openBlankDialog = (path, label) =>
    // where OCR saw writing, the sensible default is "unreadable", never "blank"
    setBlankDialog({
      path, label, note: "",
      kind: view?.fields?.[path]?.machine && !isEmptyInSource({ ...view.fields[path], origin: "unresolved", value: null })
        ? "unreadable" : "blank",
    });
  const submitBlank = async () => {
    const note = blankDialog.note.trim();
    const doc = await patchRecord(
      "blank",
      [{ action: "confirm_blank", path: blankDialog.path, reason: blankDialog.kind, note }],
      "Field documented as blank.",
    );
    if (doc) setBlankDialog(null);
  };

  /*
   * Table helpers (explicit, audited human actions; nothing is invented):
   *   - confirm every OCR value in a year block after checking it;
   *   - document every EMPTY cell the machine saw no ink in as blank.
   *     Unreadable cells (ink, no usable reading) are never included.
   */
  const blockLeaves = (blockId) =>
    Object.entries(view?.fields || {}).filter(([p]) => p.startsWith(`${blockPath(blockId)}.rows.`));
  const confirmTableOcr = (blockId) => {
    const changes = blockLeaves(blockId)
      .filter(([, fs]) => fs.origin === "automatic" && !fs.verified)
      .map(([path]) => ({ action: "verify", path }));
    if (!changes.length) {
      toast.info("No unverified OCR values in this table.");
      return;
    }
    if (!window.confirm(`Confirm ${changes.length} OCR value(s) in this table as checked against the original?`)) return;
    patchRecord("confirm", changes, `${changes.length} table value(s) confirmed.`);
  };
  const blankEmptyCells = (blockId) => {
    const changes = blockLeaves(blockId)
      .filter(([path, fs]) => isEmptyInSource(fs) && !path.endsWith(".subject"))
      .map(([path]) => ({ action: "confirm_blank", path, reason: "blank",
        note: "empty cell in the source table" }));
    if (!changes.length) {
      toast.info("No empty cells without an OCR reading in this table.");
      return;
    }
    if (!window.confirm(
      `Mark ${changes.length} empty cell(s) as blank in the source?\n\n` +
      "Only cells with no value and no OCR reading are included; unreadable cells are left for you to review.",
    )) return;
    patchRecord("blank", changes, `${changes.length} empty cell(s) documented as blank.`);
  };

  /*
   * Structure (H3): year blocks and subject rows, via the H1 change actions.
   * Ids are created by the server; removed content stays in the audit history.
   */
  /* A regular academic year or a separate summer / remedial session (never merged). */
  const addBlock = (sessionType) =>
    patchRecord(
      "structure",
      [{ action: "add_block", period_count: Number(newBlockPeriods), session_type: sessionType }],
      sessionType === "regular" ? "Academic year added." : "Session added.",
    );
  const setSessionType = (blockId, choice) => {
    if (!choice) return;
    let value = choice;
    if (choice === "other") {
      const described = window.prompt("Describe the session type exactly as documented on the source:");
      if (!described || !described.trim()) return;
      value = `other: ${described.trim()}`;
    }
    patchRecord("structure", [{ action: "set", path: `${blockPath(blockId)}.session_type`, value }],
      "Session type saved.");
  };
  /* The source has no such column for this block: document every unresolved cell in it (explicit, audited). */
  const blankColumn = (blockId, key, label) => {
    // Scope: THIS block only. Cells where OCR saw writing (a reading or an
    // "unreadable" status) are never included: writing means the column exists.
    const column = blockLeaves(blockId).filter(([path, fs]) => path.endsWith(`.${key}`) && fs.origin === "unresolved");
    const changes = column
      .filter(([, fs]) => isEmptyInSource(fs))
      .map(([path]) => ({ action: "confirm_blank", path, reason: "not_on_form",
        note: `the "${label}" column is not on this form` }));
    const skipped = column.length - changes.length;
    if (!changes.length) {
      toast.info(skipped
        ? `${skipped} "${label}" cell(s) have OCR evidence of writing, so they were not marked. Review them individually.`
        : `No unresolved "${label}" cells in this block.`);
      return;
    }
    if (!window.confirm(
      `Document the "${label}" column as not present on this form for ${changes.length} row(s) in this block only?\n\n` +
      (skipped ? `${skipped} cell(s) with OCR evidence of writing are left for individual review.\n` : "") +
      "Cells with a value are not changed.",
    )) return;
    patchRecord("blank", changes, `"${label}" documented as not on this form.`);
  };
  const removeBlock = (blockId, index) => {
    const populated = hasContent(view, blockPath(blockId));
    if (populated && !window.confirm(
      `Remove year block ${index + 1} and all of its rows?\n\n` +
      "It contains entered values, OCR readings or confirmations. The removed content is kept in the record's audit history.",
    )) return;
    patchRecord("structure", [{ action: "remove_block", block_id: blockId }], "Year block removed.");
  };
  const addRow = (blockId) =>
    patchRecord("structure", [{ action: "add_row", block_id: blockId }], "Subject row added.");
  const removeRow = (blockId, rowId, rowIndex) => {
    const populated = hasContent(view, rowPath(blockId, rowId));
    if (populated && !window.confirm(
      `Remove row ${rowIndex + 1}? It contains values or confirmations. ` +
      "The removed content is kept in the record's audit history.",
    )) return;
    patchRecord("structure", [{ action: "remove_row", block_id: blockId, row_id: rowId }], "Row removed.");
  };
  const changePeriodCount = (blockId, current, next) => {
    if (Number(next) === current) return;
    if (Number(next) < current && !window.confirm(
      `Reduce this block from ${current} to ${next} grading periods?\n\n` +
      "This is refused if a period to be removed holds a value, an OCR reading or a confirmation.",
    )) return;
    patchRecord("structure", [{ action: "set_period_count", block_id: blockId, period_count: Number(next) }],
      "Grading periods updated.");
  };

  /* Place an unassigned OCR reading into a cell of the same entry (the reading itself never changes). */
  const assignReading = (path, readingId, label) => {
    if (!window.confirm(`Place this OCR reading in "${label}"? It is marked as checked by you; correct it afterwards if needed.`)) return;
    patchRecord("confirm", [{ action: "assign_reading", path, reading_id: readingId }], "OCR reading placed.");
  };

  /* Source documents and pages, as supplied by the registrar - nothing inferred. */
  const addDocument = () => {
    const label = window.prompt("Describe the source document (e.g. 'Form 137, original', 'Transcript from previous school'):");
    if (label === null) return;
    patchRecord("structure", [{ action: "add_document", label: label.trim() || null }], "Source document added.");
  };
  const addPage = (documentId) => {
    const raw = window.prompt("Page number as printed or counted (leave empty if unknown):");
    if (raw === null) return;
    const n = raw.trim() ? Number(raw.trim()) : null;
    if (raw.trim() && !(Number.isInteger(n) && n >= 1)) {
      toast.error("Enter a whole page number, or leave it empty.");
      return;
    }
    patchRecord("structure", [{ action: "add_page", document_id: documentId, page_number: n, label: null }],
      "Page added.");
  };
  const pageOptions = (view?.documents || []).flatMap((d, di) =>
    (d.pages || []).map((p, pi) => ({
      key: `${d.document_id}|${p.page_id}`,
      document_id: d.document_id,
      page_id: p.page_id,
      label: `${d.label || `Document ${di + 1}`} · ${p.page_number ? `page ${p.page_number}` : `page ${pi + 1} (number unknown)`}`,
    })),
  );
  const placementText = (blk) =>
    blk.placements.length
      ? blk.placements.map((pl) => {
          const opt = pageOptions.find((o) => o.page_id === pl.page_id);
          return `${opt ? opt.label : "unknown page"}${pl.panel_label ? ` · ${pl.panel_label}` : ""}`;
        }).join(" + ")
      : "not associated with a source page";
  const setPlacement = (blk, key) => {
    const opt = pageOptions.find((o) => o.key === key);
    const placements = opt
      ? [{ document_id: opt.document_id, page_id: opt.page_id, panel_label: blk.placements[0]?.panel_label ?? null }]
      : [];
    patchRecord("structure", [{ action: "set_block_placement", block_id: blk.block_id, placements }],
      "Source page saved.");
  };
  const setPanelLabel = (blk) => {
    if (!blk.placements.length) return;
    const label = window.prompt("Panel as it appears on the page (e.g. 'left', 'upper right'); empty to clear:",
      blk.placements[0].panel_label || "");
    if (label === null) return;
    const placements = blk.placements.map((pl, i) => (i === 0 ? { ...pl, panel_label: label.trim() || null } : pl));
    patchRecord("structure", [{ action: "set_block_placement", block_id: blk.block_id, placements }],
      "Panel saved.");
  };

  /*
   * Jump to a specific field and switch to edit mode
   */
  const handleJumpAndEdit = (elementId) => {
    if (readOnly) return;
    if (!isEditing) handleEdit();
    setTimeout(() => {
      const el = document.getElementById(elementId);
      if (el) {
        el.scrollIntoView({ behavior: "smooth", block: "center" });
        const input = el.querySelector("input") || el;
        input.focus?.();
      }
    }, 100);
  };

  /* Scroll to the cell / field for a server record path (else its row, block, table) and flash it. */
  const jumpToRecordPath = (path, opened = false) => {
    const m = String(path).match(/^academic_blocks\.([^.]+)\.rows\.[^.]+\.(.+)$/);
    if (!opened && m && !ENTRY_COLUMNS.some(([k]) => k === m[2]) && !showOtherCols[m[1]]) {
      setShowOtherCols((cur) => ({ ...cur, [m[1]]: true }));
      setTimeout(() => jumpToRecordPath(path, true), 60);
      return;
    }
    setSelectedPath(path);
    const targetId = jumpTargets(path).find((id) => document.getElementById(id));
    const el = targetId && document.getElementById(targetId);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "center" });
      setHighlightedFieldId(targetId);
      setTimeout(() => setHighlightedFieldId(null), 2000);
    }
  };

  /* Approval and rejection are decided by the server (H1 approval policy). */
  const handleApprove = async () => {
    setProblems([]);
    await runAction(
      "approve",
      () => recordsApi.approve(record.id, record.version),
      "Record approved.",
    );
  };

  const handleReject = async () => {
    const reason = rejectReason.trim();
    if (!reason) return;
    const doc = await runAction(
      "reject",
      () => recordsApi.reject(record.id, record.version, reason),
      "Record rejected.",
    );
    if (doc) {
      setRejectOpen(false);
      setRejectReason("");
    }
  };

  /*
   * Render a single form field with human-in-the-loop review enhancements
   */
  /* Explicit choice for a field both users changed (never an automatic overwrite). */
  const renderConflict = (path) => {
    const c = conflicts.find((x) => x.path === path);
    if (!c) return null;
    return (
      <div className="mt-1 space-y-1 rounded border border-red-300 bg-red-50/70 p-1.5 text-[11px] text-red-950">
        <div>
          Saved by another user:{" "}
          <strong className="font-mono">
            {c.theirs || (c.theirsOrigin === "confirmed_blank" ? "(blank in source)" : "(empty)")}
          </strong>
        </div>
        <div>
          Yours: <strong className="font-mono">{c.mine || "(cleared)"}</strong>
        </div>
        <div className="flex gap-1">
          <Button type="button" size="xs" variant="outline" className="h-5 text-[11px]"
            onClick={() => chooseConflict(path, "mine")}>
            Keep mine
          </Button>
          <Button type="button" size="xs" variant="outline" className="h-5 text-[11px]"
            onClick={() => chooseConflict(path, "theirs")}>
            Use theirs
          </Button>
        </div>
      </div>
    );
  };

  const renderField = (label, path) => {
    const fs = view?.fields?.[path];
    const st = fieldStatus(fs);
    const value = isEditing ? valueOf(view, edits, path) : serverValue(view, path);
    const needsReview = st.needsReview;
    const isConfirmed = st.confirmed;
    const provValue = st.suggestion;
    const isBlank = st.origin === "confirmed_blank";
    const isConflict = conflicts.some((c) => c.path === path);
    const canBlank = fs && !NON_BLANK_PATHS.includes(path);

    const elementId = domIdFor(path);
    const isHighlighted = highlightedFieldId === elementId;

    return (
      <div
        id={elementId}
        key={path}
        onClickCapture={() => setSelectedPath(path)}
        onFocusCapture={() => setSelectedPath(path)}
        className={`space-y-2 rounded-lg p-2.5 transition-all duration-300 ${
          isHighlighted
            ? "ring-2 ring-primary ring-offset-2 bg-primary/5"
            : isConflict
              ? "border border-red-300 bg-red-50/30"
              : needsReview && !readOnly
                ? "border border-dashed border-amber-300 bg-amber-50/30 dark:border-amber-700 dark:bg-amber-950/15"
                : ""
        }`}
      >
        <div className="flex items-center justify-between gap-2">
          <label
            htmlFor={elementId}
            className="text-xs font-medium uppercase tracking-wider text-muted-foreground"
          >
            {label}
          </label>
          <div className="flex items-center gap-1.5 flex-wrap justify-end">
            {isConflict && (
              <Badge variant="outline" className="border-red-400 bg-red-50 text-[10px] text-red-800">
                Changed by another user
              </Badge>
            )}
            {needsReview && (
              <Badge
                variant="outline"
                className="border-amber-400 bg-amber-50 text-[10px] text-amber-800 font-semibold"
              >
                <AlertTriangle className="mr-0.5 size-3 text-amber-600" />
                {st.origin === "unresolved"
                  ? "Unresolved"
                  : st.confidence
                    ? `OCR, not verified (${st.confidence}%)`
                    : "OCR, not verified"}
              </Badge>
            )}
            {!needsReview && st.origin && st.origin !== "automatic" && (
              <Badge variant="outline" className="text-[10px] font-medium">
                {ORIGIN_LABELS[st.origin]}
              </Badge>
            )}
            {isConfirmed && (
              <Badge
                variant="outline"
                className="border-emerald-400 bg-emerald-50 text-[10px] text-emerald-800 font-medium"
              >
                <CheckCircle2 className="mr-0.5 size-3 text-emerald-600" />
                Verified
              </Badge>
            )}
          </div>
        </div>

        {isEditing && !readOnly ? (
          <div className="space-y-1.5">
            <Input
              id={elementId}
              value={value ?? ""}
              onChange={(event) => handleChange(path, event.target.value)}
              className="bg-background"
            />
            {renderConflict(path)}
            {provValue && provValue !== value && (
              <div className="flex items-center justify-between text-xs text-muted-foreground bg-muted/40 px-2 py-1 rounded">
                <span className="truncate">
                  OCR reading:{" "}
                  <strong className="font-mono text-foreground">{provValue}</strong>
                </span>
                <Button
                  type="button"
                  size="xs"
                  variant="ghost"
                  className="h-5 text-[11px] text-primary"
                  onClick={() => handleChange(path, provValue)}
                >
                  Use OCR reading
                </Button>
              </div>
            )}
          </div>
        ) : (
          <div>
            {needsReview && !readOnly ? (
              <div className="space-y-2">
                {provValue ? (
                  <div className="flex flex-col gap-1.5 rounded-md border border-amber-300 bg-amber-100/50 p-2 text-sm dark:border-amber-800 dark:bg-amber-950/40">
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5 min-w-0">
                        <span className="text-[10px] font-bold uppercase tracking-wider text-amber-800 dark:text-amber-300">
                          OCR reading:
                        </span>
                        <span className="font-mono text-sm font-semibold text-foreground truncate">
                          {provValue}
                        </span>
                      </div>
                      <div className="flex items-center gap-1.5 shrink-0">
                        <Button
                          type="button"
                          size="xs"
                          disabled={Boolean(busy)}
                          className="bg-emerald-600 hover:bg-emerald-700 text-white font-medium shadow-2xs"
                          onClick={() => handleConfirmField(path)}
                        >
                          <Check className="mr-1 size-3" /> Confirm
                        </Button>
                        <Button
                          type="button"
                          size="xs"
                          variant="outline"
                          className="border-amber-300 text-amber-900 hover:bg-amber-100 dark:border-amber-700 dark:text-amber-200"
                          onClick={() => handleJumpAndEdit(elementId)}
                        >
                          <Edit3 className="mr-1 size-3" /> Correct
                        </Button>
                      </div>
                    </div>
                    {st.reason && (
                      <p className="text-[11px] text-amber-800/90 dark:text-amber-300/90">
                        Reason: {st.reason}
                      </p>
                    )}
                  </div>
                ) : (
                  <div className="flex items-center justify-between gap-2 rounded-md border border-dashed border-muted-foreground/30 bg-muted/20 px-3 py-2 text-sm">
                    <span className="text-xs text-muted-foreground italic">
                      No value detected — enter it manually, or document it as blank
                    </span>
                    <div className="flex items-center gap-1.5 shrink-0">
                      <Button
                        type="button"
                        size="xs"
                        variant="outline"
                        onClick={() => handleJumpAndEdit(elementId)}
                      >
                        <Edit3 className="mr-1 size-3" /> Enter
                      </Button>
                      {canBlank && (
                        <Button
                          type="button"
                          size="xs"
                          variant="ghost"
                          disabled={Boolean(busy)}
                          onClick={() => openBlankDialog(path, label)}
                        >
                          Blank in source
                        </Button>
                      )}
                    </div>
                  </div>
                )}
              </div>
            ) : (
              <div className="rounded-md border bg-background px-3 py-2.5 text-sm font-medium flex items-center justify-between gap-2">
                {isBlank ? (
                  <span className="text-xs font-normal italic text-muted-foreground">
                    {blankReasonLabel(st.blankReason)}{st.note ? ` — ${st.note}` : ""}
                  </span>
                ) : (
                  <span>{value || "—"}</span>
                )}
                {!readOnly && !isBlank && canBlank && !value && (
                  <Button type="button" size="xs" variant="ghost" onClick={() => openBlankDialog(path, label)}>
                    Blank in source
                  </Button>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    );
  };

  /*
   * One academic table cell (subject, grading period, final rating, units,
   * remarks). Same server actions as fields: edit, confirm, blank in source.
   */
  const renderCell = (path, label, rowName) => {
    const fs = view?.fields?.[path];
    const st = fieldStatus(fs);
    const elementId = domIdFor(path);
    const isConflict = conflicts.some((c) => c.path === path);
    const value = serverValue(view, path);
    const highlighted = highlightedFieldId === elementId;
    return (
      <td
        key={path}
        id={elementId}
        onClickCapture={() => setSelectedPath(path)}
        onFocusCapture={() => setSelectedPath(path)}
        className={`p-1.5 align-top ${
          highlighted
            ? "ring-2 ring-primary ring-inset bg-primary/5"
            : isConflict
              ? "bg-red-50"
              : st.needsReview && isDraft
                ? "bg-amber-50/60"
                : ""
        }`}
        title={st.origin ? `${ORIGIN_LABELS[st.origin]}${st.confirmed ? ", verified" : ""}` : undefined}
      >
        {isEditing && !readOnly ? (
          <>
            <Input
              aria-label={`${label}${rowName ? ` for ${rowName}` : ""}`}
              value={valueOf(view, edits, path)}
              placeholder={st.suggestion ? `OCR: ${st.suggestion}` : ""}
              onChange={(event) => handleChange(path, event.target.value)}
              className="h-8 min-w-[4.5rem] px-2 text-sm"
            />
            {renderConflict(path)}
          </>
        ) : (
          <div className="flex min-h-8 flex-col justify-center gap-0.5">
            {st.origin === "confirmed_blank" ? (
              <span className="text-xs italic text-muted-foreground" title={st.note || undefined}>
                {blankReasonLabel(st.blankReason, true)}
              </span>
            ) : value ? (
              <span className="flex items-center gap-1">
                {value}
                {st.confirmed && <CheckCircle2 className="size-3 text-emerald-600" aria-label="verified" />}
              </span>
            ) : st.suggestion ? (
              <span className="text-xs text-amber-800">
                OCR: {st.suggestion}?
                {st.alternative && (
                  <span className="block text-[10px] text-muted-foreground">
                    similar listed subject: {st.alternative} (not applied)
                  </span>
                )}
              </span>
            ) : (
              <span className="text-muted-foreground">—</span>
            )}
            {isDraft && st.needsReview && (
              <span className="flex gap-0.5">
                {(value || st.suggestion) && (
                  <Button type="button" size="xs" variant="ghost" className="h-5 px-1 text-[10px] text-emerald-700"
                    disabled={Boolean(busy)} onClick={() => handleConfirmField(path)}
                    aria-label={`Confirm ${label}`}>
                    <Check className="size-3" />
                  </Button>
                )}
                {!value && (
                  <Button type="button" size="xs" variant="ghost" className="h-5 px-1 text-[10px]"
                    onClick={() => handleJumpAndEdit(elementId)} aria-label={`Enter ${label}`}>
                    <Edit3 className="size-3" />
                  </Button>
                )}
                {!value && (
                  <Button type="button" size="xs" variant="ghost" className="h-5 px-1 text-[10px]"
                    disabled={Boolean(busy)}
                    onClick={() => openBlankDialog(path, `${label}${rowName ? ` (${rowName})` : ""}`)}>
                    blank
                  </Button>
                )}
              </span>
            )}
          </div>
        )}
      </td>
    );
  };

  /* Session type: chosen from a fixed list (server-validated), saved immediately and audited. */
  const renderSessionField = (blockId) => {
    const path = `${blockPath(blockId)}.session_type`;
    const fs = view?.fields?.[path];
    if (!fs) return null;
    const value = serverValue(view, path);
    const st = fieldStatus(fs);
    const elementId = domIdFor(path);
    return (
      <div
        id={elementId}
        key={path}
        onClickCapture={() => setSelectedPath(path)}
        className={`space-y-2 rounded-lg p-2.5 ${
          highlightedFieldId === elementId
            ? "ring-2 ring-primary ring-offset-2 bg-primary/5"
            : st.needsReview && !readOnly
              ? "border border-dashed border-amber-300 bg-amber-50/30"
              : ""
        }`}
      >
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs font-medium uppercase tracking-wider text-muted-foreground">Session Type</span>
          {st.needsReview && (
            <Badge variant="outline" className="border-amber-400 bg-amber-50 text-[10px] text-amber-800 font-semibold">
              Not set
            </Badge>
          )}
        </div>
        {canEdit ? (
          <select
            aria-label="Session type"
            className="h-9 w-full rounded-md border bg-background px-2 text-sm"
            value={value ? (value.startsWith("other:") ? "other" : value) : ""}
            disabled={Boolean(busy)}
            onChange={(e) => setSessionType(blockId, e.target.value)}
          >
            <option value="" disabled>Choose as documented on the source…</option>
            {SESSION_TYPES.map(([k, label]) => (
              <option key={k} value={k}>{k === "other" && value.startsWith("other:") ? sessionLabel(value) : label}</option>
            ))}
          </select>
        ) : (
          <div className="rounded-md border bg-background px-3 py-2.5 text-sm font-medium">{sessionLabel(value || null)}</div>
        )}
      </div>
    );
  };

  /* Left panel: what the registrar is transcribing right now, and where it is on the paper. */
  const selectedEvidence = selectedPath && view?.fields?.[selectedPath] ? evidenceOf(view.fields[selectedPath]) : null;

  const canEdit = Boolean(record?.permissions?.can_edit ?? isDraft);
  const canApprove = Boolean(record?.permissions?.can_approve);
  const canReject = Boolean(record?.permissions?.can_reject);

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="space-y-2">
        <Button
          variant="ghost"
          size="sm"
          onClick={() => {
            if (hasUnsavedChanges && !window.confirm("Leave without saving your changes?")) return;
            navigate(-1);
          }}
          className="-ml-2 text-muted-foreground hover:text-primary"
        >
          <ArrowLeft className="mr-2 size-4" />
          Back to Upload
        </Button>

        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-xl font-semibold tracking-tight">
            Review Form 137
          </h1>

          <Badge
            variant="secondary"
            className={
              record?.status === "approved"
                ? "bg-green-100 text-green-700 hover:bg-green-100"
                : record?.status === "rejected"
                  ? "bg-red-100 text-red-700 hover:bg-red-100"
                  : "bg-blue-100 text-blue-700 hover:bg-blue-100"
            }
          >
            {record?.status === "approved"
              ? "Approved (read-only)"
              : record?.status === "rejected"
                ? "Rejected (read-only)"
                : `Draft${record ? ` · v${record.version}` : ""}`}
          </Badge>
          {record?.source?.integrity === "server_signed" && (
            <Badge variant="outline" className="text-[10px] font-normal">
              Original OCR output preserved
            </Badge>
          )}
        </div>

        <p className="text-sm text-muted-foreground">
          Review the digitized information against the original Form 137 before
          approving the request.
        </p>
      </div>

      {/* Request Information */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Request Information</CardTitle>

          <CardDescription>
            Information associated with this Form 137 request.
          </CardDescription>
        </CardHeader>

        <CardContent>
          <div className="grid grid-cols-1 gap-6 sm:grid-cols-2 lg:grid-cols-4">
            <div className="space-y-1">
              <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                Requestor
              </p>

              <p className="font-semibold">{request?.name || "—"}</p>
            </div>

            <div className="space-y-1">
              <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                LRN
              </p>

              <p className="font-semibold">{request?.lrn || "—"}</p>
            </div>

            <div className="space-y-1">
              <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                Academic Year
              </p>

              <p className="font-semibold">{request?.academic_year || "—"}</p>
            </div>

            <div className="space-y-1">
              <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                Request ID
              </p>

              <p className="font-semibold">{request?.request_id || "—"}</p>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Side-by-Side Review Section */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2 items-start">
        {/* Original Document Preview (Left Column) */}
        <Card className="overflow-hidden xl:sticky xl:top-6 flex flex-col">
          <CardHeader className="py-3 px-4 border-b bg-muted/20">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <CardTitle className="text-sm font-semibold flex items-center gap-2">
                  <span>Original Form 137 (source paper)</span>
                  <Badge variant="outline" className="text-[10px] font-normal">
                    Template {detectedTemplateEra || request?.template || "Auto"}
                  </Badge>
                </CardTitle>
                <CardDescription className="text-xs">
                  Read each entry here, then transcribe or confirm it on the right. Drag to pan.
                </CardDescription>
              </div>

              {/* Zoom Controls */}
              <div className="flex items-center gap-1">
                <Button
                  size="icon-xs"
                  variant="outline"
                  title="Zoom Out"
                  disabled={zoomLevel <= 50}
                  onClick={() => setZoomLevel((z) => Math.max(50, z - 25))}
                >
                  <ZoomOut className="size-3.5" />
                </Button>
                <span className="text-[11px] font-mono text-muted-foreground w-11 text-center">
                  {zoomLevel}%
                </span>
                <Button
                  size="icon-xs"
                  variant="outline"
                  title="Zoom In"
                  disabled={zoomLevel >= 300}
                  onClick={() => setZoomLevel((z) => Math.min(300, z + 25))}
                >
                  <ZoomIn className="size-3.5" />
                </Button>
                <Button
                  size="icon-xs"
                  variant="ghost"
                  title="Reset Zoom"
                  onClick={() => setZoomLevel(100)}
                >
                  <RotateCcw className="size-3.5" />
                </Button>
              </div>
            </div>
          </CardHeader>

          <CardContent
            ref={panRef}
            className="p-0 overflow-auto bg-muted/30 min-h-[460px] max-h-[calc(100vh-260px)] flex items-start justify-center cursor-grab active:cursor-grabbing select-none"
            onMouseDown={(e) => {
              const el = panRef.current;
              if (!el) return;
              panState.current = { x: e.clientX, y: e.clientY, left: el.scrollLeft, top: el.scrollTop };
            }}
            onMouseMove={(e) => {
              const el = panRef.current;
              const p = panState.current;
              if (!el || !p) return;
              el.scrollLeft = p.left - (e.clientX - p.x);
              el.scrollTop = p.top - (e.clientY - p.y);
            }}
            onMouseUp={() => { panState.current = null; }}
            onMouseLeave={() => { panState.current = null; }}
          >
            {backendPreviewUri || (previewUrl && !blobPreviewFailed) ? (
              <div className="p-4 flex items-center justify-center w-full transition-transform duration-150 origin-top">
                <div
                  className="relative inline-block"
                  style={{ transform: `scale(${zoomLevel / 100})`, transformOrigin: "top center" }}
                >
                <img
                  draggable={false}
                  src={backendPreviewUri || previewUrl}
                  alt="Original Form 137"
                  onError={() => {
                    if (!backendPreviewUri) {
                      setBlobPreviewFailed(true);
                    }
                  }}
                  className="rounded border bg-white shadow-md max-w-full object-contain"
                />
                {selectedEvidence?.kind === "box" && (
                  <div
                    aria-label="Source location of the selected entry"
                    className="pointer-events-none absolute rounded-sm border-2 border-primary bg-primary/10"
                    style={{
                      left: `${selectedEvidence.box.x * 100}%`,
                      top: `${selectedEvidence.box.y * 100}%`,
                      width: `${selectedEvidence.box.w * 100}%`,
                      height: `${selectedEvidence.box.h * 100}%`,
                    }}
                  />
                )}
                </div>
              </div>
            ) : (
              <div className="flex flex-col items-center justify-center p-12 text-center text-muted-foreground">
                <FileText className="size-12 mb-3 text-muted-foreground/50" />
                <p className="text-sm font-medium">Document Preview</p>
                <p className="text-xs mt-1 text-muted-foreground">
                  {file?.name ||
                    "The source image is not stored with the record. Re-open it from the request upload to compare."}
                </p>
              </div>
            )}
          </CardContent>

          {/* Evidence for the entry being transcribed */}
          <div className="border-t px-4 py-2.5 text-xs space-y-0.5" aria-live="polite">
            {selectedPath && view ? (
              <>
                <div className="font-semibold text-foreground">Transcribing: {labelFor(view, selectedPath)}</div>
                <div className="text-muted-foreground">
                  {!selectedEvidence || selectedEvidence.kind === "none"
                    ? "No machine reading: transcribe this entry from the paper."
                    : selectedEvidence.reading
                      ? `OCR reading: ${selectedEvidence.reading}${selectedEvidence.confidence != null ? ` (confidence ${selectedEvidence.confidence}%)` : ""} — not accepted until you confirm it.`
                      : "OCR found no usable reading: enter it from the paper, or document it as blank / unavailable."}
                </div>
                {selectedEvidence && selectedEvidence.kind !== "none" && (
                  <div className="text-muted-foreground">Read from: {selectedEvidence.column}</div>
                )}
                <div className="text-muted-foreground">
                  {selectedEvidence?.kind === "box"
                    ? "Source location highlighted on the page."
                    : selectedEvidence?.kind === "unmapped"
                      ? "Source location recorded, but it cannot be shown on this image yet (source mapping: H4)."
                      : "Source location not available for this entry — locate it on the paper manually."}
                </div>
              </>
            ) : (
              <div className="text-muted-foreground">Select a field or table cell to see its source evidence.</div>
            )}
          </div>

          <div className="border-t px-4 py-2 bg-muted/10 flex items-center justify-between text-xs text-muted-foreground">
            <span className="truncate max-w-[240px] font-medium">
              {file?.name}
            </span>
            <span>
              {file?.size ? `${(file.size / 1024).toFixed(1)} KB` : ""}
            </span>
          </div>
        </Card>

        {/* Digitized Data & Interactive Verification (Right Column) */}
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <CardTitle className="text-base">Academic Record Transcription</CardTitle>

                <CardDescription>
                  Transcribe and verify every entry against the original paper. OCR readings are
                  only suggestions: nothing is final until you confirm or enter it.
                </CardDescription>
              </div>

              <div className="flex items-center gap-3">
                <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
                  <span className="font-medium">Mode:</span>
                  <select
                    value={restorationMode}
                    onChange={(e) => {
                      const newMode = e.target.value;
                      setRestorationMode(newMode);
                      runDigitization(newMode);
                    }}
                    className="rounded border border-input bg-background px-2 py-1 text-xs font-medium"
                    disabled={isDigitizing || Boolean(record)}
                    title={record ? "The draft is saved; re-extraction is disabled to avoid a second draft." : undefined}
                  >
                    <option value="auto">Auto Adaptive</option>
                    <option value="deep">Always Deep</option>
                    <option value="standard">Standard Only</option>
                  </select>
                </div>

                {!isEditing && !readOnly && canEdit && (
                  <Button variant="outline" size="sm" onClick={handleEdit} disabled={Boolean(busy)}>
                    <Edit3 className="mr-2 size-4" />
                    Edit Data
                  </Button>
                )}
              </div>
            </div>
          </CardHeader>

          <CardContent className="space-y-5">
            {readOnly && record && (
              <div className="flex items-start gap-2.5 rounded-lg border p-3 text-sm bg-muted/30">
                <ShieldAlert className="size-5 shrink-0 text-muted-foreground mt-0.5" />
                <div>
                  <strong>
                    {record.status === "approved" ? "Approved record" : "Rejected record"} — read-only.
                  </strong>{" "}
                  {record.status === "approved"
                    ? `Approved ${record.approval?.approved_at ? new Date(record.approval.approved_at).toLocaleString() : ""} by ${record.approval?.approver_role || "an authorized user"}.`
                    : `Reason: ${record.rejection?.reason || "—"}`}{" "}
                  Changes require a new revision.
                </div>
              </div>
            )}

            {apiError && digitizationStatus === "success" && (
              <div
                role="alert"
                className={`flex items-start justify-between gap-3 rounded-lg border p-3 text-sm ${
                  apiError.kind === "conflict"
                    ? "border-red-300 bg-red-50/80 text-red-950"
                    : "border-amber-300 bg-amber-50/80 text-amber-950"
                }`}
              >
                <span>{apiError.text}</span>
                <Button size="xs" variant="ghost" onClick={() => setApiError(null)}>
                  <X className="size-3" />
                </Button>
              </div>
            )}

            {isDraft && pending.length > 0 ? (
              <div className="flex flex-col gap-2.5 rounded-lg border border-amber-300 bg-amber-50/80 p-3.5 text-amber-950 dark:border-amber-800 dark:bg-amber-950/30 dark:text-amber-200">
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-start gap-2.5">
                    <ShieldAlert className="size-5 shrink-0 text-amber-600 dark:text-amber-400 mt-0.5" />
                    <div>
                      <h4 className="text-sm font-semibold text-amber-900 dark:text-amber-200">
                        {pending.length} item(s) to resolve before approval
                      </h4>
                      <p className="text-xs text-amber-800/90 dark:text-amber-300/90 mt-0.5">
                        Confirm OCR readings, enter what the system could not read, or
                        document fields that are blank or unavailable in the source.
                      </p>
                    </div>
                  </div>
                  <Button
                    size="xs"
                    className="bg-amber-600 hover:bg-amber-700 text-white shrink-0 font-medium shadow-2xs"
                    onClick={() => jumpToRecordPath(pending[0].path)}
                  >
                    Jump to Next
                  </Button>
                </div>
                <div className="flex flex-wrap items-center gap-1.5 pt-1 border-t border-amber-200/80 dark:border-amber-900/60">
                  {pending.slice(0, 12).map((p) => (
                    <Button
                      key={`${p.path}-${p.reason}`}
                      size="xs"
                      variant="outline"
                      className="h-6 text-[11px] border-amber-300 bg-amber-100/70 hover:bg-amber-200 text-amber-900 font-medium"
                      onClick={() => jumpToRecordPath(p.path)}
                    >
                      {labelFor(view, p.path)} →
                    </Button>
                  ))}
                  {pending.length > 12 && (
                    <span className="text-[11px]">+{pending.length - 12} more</span>
                  )}
                </div>
              </div>
            ) : isDraft ? (
              <div className="flex items-center gap-2.5 rounded-lg border border-emerald-300 bg-emerald-50/80 p-3 text-emerald-950 dark:border-emerald-800 dark:bg-emerald-950/30 dark:text-emerald-200">
                <CheckCircle2 className="size-5 shrink-0 text-emerald-600 dark:text-emerald-400" />
                <div className="text-xs">
                  <strong className="font-semibold">Every field is resolved.</strong>{" "}
                  The record can be submitted for approval.
                </div>
              </div>
            ) : null}

            {/* Auto-restoration recovery notice */}
            {restoredFields.length > 0 && (
              <div className="flex items-center gap-2 rounded-md border border-amber-200 bg-amber-50/70 px-3.5 py-2.5 text-xs text-amber-900 dark:border-amber-800 dark:bg-amber-950/20 dark:text-amber-200">
                <Sparkles className="size-4 shrink-0 text-amber-600" />
                <span>
                  <strong>
                    Adaptive Restoration Recovered {restoredFields.length}{" "}
                    field(s):
                  </strong>{" "}
                  Directional crease shadows and paper degradation were filtered
                  using PreP-OCR median fusion and digital restoration.
                </span>
              </div>
            )}

            {responseMessage && (
              <p className="rounded-md border bg-muted/20 px-3 py-2 text-sm text-muted-foreground">
                {responseMessage}
              </p>
            )}

            {/* Student Section */}
            <section className="space-y-3">
              <h3 className="text-sm font-semibold">Student</h3>
              <div className="grid gap-4 sm:grid-cols-2">
                {STUDENT_FIELDS.map(([k, label]) => renderField(label, `student.${k}`))}
              </div>
            </section>

            <Separator />

            {/* School Section */}
            <section className="space-y-3">
              <h3 className="text-sm font-semibold">School</h3>
              <div className="grid gap-4 sm:grid-cols-2">
                {SCHOOL_FIELDS.map(([k, label]) => renderField(label, `school.${k}`))}
              </div>
            </section>

            <Separator />

            {/* Academic records: academic years and separate summer / remedial sessions (stable ids) */}
            <section className="space-y-3" id="field-grades-subjects-table">
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="text-sm font-semibold">Academic Records</h3>
                  <p className="text-xs text-muted-foreground">
                    One block per academic year or session, in the order on the paper. Add every subject
                    exactly as written — there is no fixed subject list. A summer or remedial retake is its
                    own block; never change the original entry.
                  </p>
                </div>
                {pending.some((p) => p.path.includes(".rows.")) && (
                  <Badge
                    variant="outline"
                    className="border-amber-400 bg-amber-50 text-[10px] text-amber-800 font-semibold shrink-0"
                  >
                    <AlertTriangle className="mr-0.5 size-3 text-amber-600" />
                    Entries need review
                  </Badge>
                )}
              </div>

              {/* Source documents and pages (several documents, several pages, several panels per page) */}
              <div className="rounded-lg border bg-muted/20 p-3 text-xs space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold">Source documents</span>
                  {canEdit && (
                    <Button type="button" size="xs" variant="outline" disabled={Boolean(busy)} onClick={addDocument}>
                      <Plus className="mr-1 size-3" /> Add document
                    </Button>
                  )}
                </div>
                {view.documents.length === 0 && (
                  <p className="text-muted-foreground">No source document recorded (manual record).</p>
                )}
                {view.documents.map((d, di) => (
                  <div key={d.document_id} className="flex flex-wrap items-center gap-2">
                    <span>{d.label || `Document ${di + 1}`}</span>
                    <span className="text-muted-foreground">
                      {d.origin === "extraction" ? "uploaded and extracted" : "recorded by staff"} ·{" "}
                      {d.pages.length
                        ? d.pages.map((p, pi) => (p.page_number ? `p.${p.page_number}` : `page ${pi + 1} (no number)`)).join(", ")
                        : "no pages yet"}
                    </span>
                    {canEdit && (
                      <Button type="button" size="xs" variant="ghost" disabled={Boolean(busy)}
                        onClick={() => addPage(d.document_id)}>
                        <Plus className="mr-1 size-3" /> Page
                      </Button>
                    )}
                  </div>
                ))}
              </div>

              {view.blocks.map((blk, blockIndex) => {
                const b = blockPath(blk.block_id);
                const blockDomId = domIdFor(b);
                const session = serverValue(view, `${b}.session_type`);
                const isSession = session && session !== "regular";
                const classifiedAs = serverValue(view, `${b}.grade_level`);
                const others = otherColumns(blk.period_count).filter(([k]) =>
                  blk.rows.some((row) => view.fields[`${rowPath(blk.block_id, row.row_id)}.${k}`]),
                );
                const othersHaveContent = others.some(([k]) =>
                  blk.rows.some((row) => {
                    const fs = view.fields[`${rowPath(blk.block_id, row.row_id)}.${k}`];
                    return fs && (fs.value || fs.machine || fs.origin !== "unresolved");
                  }),
                );
                const othersOpen = showOtherCols[blk.block_id] ?? othersHaveContent;
                const otherPending = pending.filter(
                  (p) => p.path.startsWith(`${b}.rows.`) &&
                    !ENTRY_COLUMNS.some(([k]) => p.path.endsWith(`.${k}`)),
                ).length;
                const cols = othersOpen ? [...ENTRY_COLUMNS, ...others] : ENTRY_COLUMNS;
                return (
                  <div
                    key={blk.block_id}
                    id={blockDomId}
                    className={`space-y-4 rounded-lg border p-3 ${
                      isSession ? "border-sky-300 bg-sky-50/30 dark:border-sky-800 dark:bg-sky-950/10" : ""
                    } ${highlightedFieldId === blockDomId ? "ring-2 ring-primary ring-offset-2" : ""}`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h4 className="flex flex-wrap items-center gap-2 text-sm font-semibold">
                        <span>Block {blockIndex + 1}</span>
                        <Badge variant="outline" className={`text-[10px] ${isSession ? "border-sky-400 text-sky-800" : ""}`}>
                          {sessionLabel(session || null)}
                        </Badge>
                        {classifiedAs && <span className="font-normal text-muted-foreground">Classified as {classifiedAs}</span>}
                        {serverValue(view, `${b}.school_year`) && (
                          <span className="font-normal text-muted-foreground">· {serverValue(view, `${b}.school_year`)}</span>
                        )}
                        <span className="text-[10px] font-normal text-muted-foreground">
                          · source: {placementText(blk)}
                        </span>
                      </h4>
                      {canEdit && (
                        <div className="flex items-center gap-2">
                          <select
                            aria-label="Source page of this block"
                            className="h-7 max-w-[11rem] rounded-md border bg-background px-1.5 text-xs"
                            value={blk.placements[0] ? `${blk.placements[0].document_id}|${blk.placements[0].page_id}` : ""}
                            disabled={Boolean(busy) || blk.placements.length > 1}
                            title={blk.placements.length > 1 ? "This block spans several regions" : undefined}
                            onChange={(e) => setPlacement(blk, e.target.value)}
                          >
                            <option value="">Source page: not set</option>
                            {pageOptions.map((o) => (
                              <option key={o.key} value={o.key}>{o.label}</option>
                            ))}
                          </select>
                          {blk.placements.length > 0 && (
                            <Button type="button" size="xs" variant="ghost" disabled={Boolean(busy)}
                              onClick={() => setPanelLabel(blk)}>
                              Panel…
                            </Button>
                          )}
                          <label className="text-xs text-muted-foreground" htmlFor={`${blockDomId}-periods`}>
                            Grading periods
                          </label>
                          <select
                            id={`${blockDomId}-periods`}
                            className="h-7 rounded-md border bg-background px-1.5 text-xs"
                            value={blk.period_count}
                            disabled={Boolean(busy)}
                            onChange={(e) => changePeriodCount(blk.block_id, blk.period_count, e.target.value)}
                          >
                            {ALLOWED_PERIOD_COUNTS.map((n) => (
                              <option key={n} value={n}>{n === 0 ? "none" : n}</option>
                            ))}
                          </select>
                          <Button
                            type="button"
                            size="xs"
                            variant="ghost"
                            className="text-destructive"
                            disabled={Boolean(busy)}
                            onClick={() => removeBlock(blk.block_id, blockIndex)}
                          >
                            <Trash2 className="mr-1 size-3" /> Remove block
                          </Button>
                        </div>
                      )}
                    </div>

                    <div className="grid gap-4 sm:grid-cols-2">
                      {BLOCK_FIELDS.map(([k, label]) =>
                        k === "session_type" ? renderSessionField(blk.block_id) : renderField(label, `${b}.${k}`),
                      )}
                    </div>

                    {canEdit && !isEditing && blk.rows.length > 0 && (
                      <div className="flex flex-wrap gap-2">
                        <Button size="xs" variant="outline" disabled={Boolean(busy)}
                          onClick={() => confirmTableOcr(blk.block_id)}>
                          <Check className="mr-1 size-3" /> Confirm checked OCR values
                        </Button>
                        <Button size="xs" variant="ghost" disabled={Boolean(busy)}
                          onClick={() => blankEmptyCells(blk.block_id)}>
                          Mark empty cells blank in source
                        </Button>
                      </div>
                    )}

                    <div className="overflow-x-auto">
                      <table className="w-full min-w-[680px] border-collapse text-left text-sm">
                        <thead>
                          <tr className="border-b text-xs text-muted-foreground">
                            {cols.map(([key, label]) => (
                              <th key={key} className={`p-2 align-bottom ${ENTRY_COLUMNS.some(([k]) => k === key) ? "font-semibold text-foreground" : "font-medium"}`}>
                                <div>{label}</div>
                                {canEdit && !isEditing && key !== "subject" && blk.rows.length > 0 && (
                                  <button
                                    type="button"
                                    className="text-[10px] font-normal text-muted-foreground underline-offset-2 hover:underline"
                                    disabled={Boolean(busy)}
                                    onClick={() => blankColumn(blk.block_id, key, label)}
                                  >
                                    not on this form
                                  </button>
                                )}
                              </th>
                            ))}
                            {canEdit && <th className="p-2" aria-label="Row actions" />}
                          </tr>
                        </thead>
                        <tbody>
                          {blk.rows.map((row, rowIndex) => {
                            const r = rowPath(blk.block_id, row.row_id);
                            const rowName = serverValue(view, `${r}.subject`) || `row ${rowIndex + 1}`;
                            const rowDomId = domIdFor(r);
                            const targets = rowColumns(blk.period_count).filter(([k]) => k !== "subject");
                            return (
                              <Fragment key={row.row_id}>
                              <tr
                                id={rowDomId}
                                className={`border-b last:border-0 ${
                                  highlightedFieldId === rowDomId ? "bg-primary/5" : ""
                                }`}
                              >
                                {cols.map(([key, label]) =>
                                  view.fields[`${r}.${key}`]
                                    ? renderCell(`${r}.${key}`, label, rowName)
                                    : <td key={key} className="p-1.5 text-xs text-muted-foreground">n/a</td>,
                                )}
                                {canEdit && (
                                  <td className="p-1.5 align-top">
                                    <Button
                                      type="button"
                                      size="xs"
                                      variant="ghost"
                                      className="text-destructive"
                                      disabled={Boolean(busy)}
                                      aria-label={`Remove ${rowName}`}
                                      onClick={() => removeRow(blk.block_id, row.row_id, rowIndex)}
                                    >
                                      <Trash2 className="size-3" />
                                    </Button>
                                  </td>
                                )}
                              </tr>
                              {row.ocr_readings.length > 0 && (
                                <tr className="border-b bg-muted/20">
                                  <td colSpan={cols.length + (canEdit ? 1 : 0)} className="px-2 py-1.5 text-[11px]">
                                    {row.ocr_readings.map((rd) => {
                                      const placedIn = targets.find(([k]) =>
                                        view.fields[`${r}.${k}`]?.machine?.assigned_from_reading === rd.reading_id);
                                      return (
                                        <div key={rd.reading_id} className="flex flex-wrap items-center gap-x-2 gap-y-1">
                                          <span className="font-semibold text-amber-900">OCR reading (not yet placed):</span>
                                          <span className="font-mono text-sm">
                                            {rd.value ?? <em className="text-muted-foreground">writing detected, not readable</em>}
                                          </span>
                                          <span className="text-muted-foreground">
                                            {rd.confidence != null ? `confidence ${rd.confidence}%` : "confidence unknown"}
                                            {rd.needs_review ? " · needs review" : ""}
                                            {" · "}{describeSourceColumn(rd.source_column)}
                                          </span>
                                          {placedIn ? (
                                            <Badge variant="outline" className="text-[10px]">placed in {placedIn[1]}</Badge>
                                          ) : canEdit && !isEditing && rd.value ? (
                                            <select
                                              aria-label="Place this OCR reading in"
                                              className="h-6 rounded border bg-background px-1 text-[11px]"
                                              value=""
                                              disabled={Boolean(busy)}
                                              onChange={(e) => {
                                                const t = targets.find(([k]) => k === e.target.value);
                                                if (t) assignReading(`${r}.${t[0]}`, rd.reading_id, t[1]);
                                              }}
                                            >
                                              <option value="">Place in… (you decide which column)</option>
                                              {targets.filter(([k]) => view.fields[`${r}.${k}`]).map(([k, label]) => (
                                                <option key={k} value={k}>{label}</option>
                                              ))}
                                            </select>
                                          ) : null}
                                        </div>
                                      );
                                    })}
                                  </td>
                                </tr>
                              )}
                              </Fragment>
                            );
                          })}
                          {blk.rows.length === 0 && (
                            <tr>
                              <td colSpan={cols.length + 1} className="p-3 text-xs text-muted-foreground">
                                No subject entries yet.{canEdit ? " Add one row for each subject written on the paper." : ""}
                              </td>
                            </tr>
                          )}
                        </tbody>
                      </table>
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      {canEdit && (
                        <Button type="button" size="xs" variant="outline" disabled={Boolean(busy)}
                          onClick={() => addRow(blk.block_id)}>
                          <Plus className="mr-1 size-3" /> Add subject entry
                        </Button>
                      )}
                      {others.length > 0 && blk.rows.length > 0 && (
                        <Button
                          type="button"
                          size="xs"
                          variant="ghost"
                          onClick={() => setShowOtherCols((cur) => ({ ...cur, [blk.block_id]: !othersOpen }))}
                        >
                          {othersOpen ? "Hide" : "Show"} other columns on the source
                          ({blk.period_count ? "ratings, " : ""}final rating, units, remarks)
                          {otherPending > 0 && !othersOpen ? ` — ${otherPending} to resolve` : ""}
                        </Button>
                      )}
                    </div>
                  </div>
                );
              })}

              {view.blocks.length === 0 && (
                <p className="text-sm text-muted-foreground">
                  No academic blocks. At least one is required for approval.
                </p>
              )}

              {canEdit && (
                <div className="flex flex-wrap items-center gap-2 rounded-lg border border-dashed p-3">
                  <span className="text-xs text-muted-foreground">New block with</span>
                  <select
                    aria-label="Grading periods for the new block"
                    className="h-7 rounded-md border bg-background px-1.5 text-xs"
                    value={newBlockPeriods}
                    onChange={(e) => setNewBlockPeriods(Number(e.target.value))}
                  >
                    {ALLOWED_PERIOD_COUNTS.map((n) => (
                      <option key={n} value={n}>{n === 0 ? "no grading-period columns" : `${n} grading periods`}</option>
                    ))}
                  </select>
                  <Button type="button" size="xs" variant="outline" disabled={Boolean(busy)} onClick={() => addBlock("regular")}>
                    <Plus className="mr-1 size-3" /> Add academic year
                  </Button>
                  <Button type="button" size="xs" variant="outline" disabled={Boolean(busy)} onClick={() => addBlock("summer")}>
                    <Plus className="mr-1 size-3" /> Add summer session
                  </Button>
                  <Button type="button" size="xs" variant="outline" disabled={Boolean(busy)} onClick={() => addBlock("remedial")}>
                    <Plus className="mr-1 size-3" /> Add remedial session
                  </Button>
                </div>
              )}
            </section>

            <Separator />

            {/* Overall Section */}
            <section className="space-y-3">
              <h3 className="text-sm font-semibold">Overall</h3>
              <div className="max-w-sm">
                {renderField("General Average", "general_average")}
              </div>
            </section>

            {isEditing && (
              <>
                <Separator />

                <div className="flex flex-col-reverse gap-3 sm:flex-row sm:justify-end">
                  <Button
                    type="button"
                    variant="outline"
                    onClick={handleCancelEdit}
                  >
                    <X className="mr-2 size-4" />
                    Cancel
                  </Button>

                  <Button
                    type="button"
                    onClick={handleSaveChanges}
                    disabled={Boolean(busy) || conflicts.length > 0}
                    title={conflicts.length ? "Resolve the conflicting fields first" : undefined}
                  >
                    <Check className="mr-2 size-4" />
                    {busy === "save"
                      ? "Saving..."
                      : conflicts.length
                        ? `Resolve ${conflicts.length} conflict(s) first`
                        : "Save Changes"}
                  </Button>
                </div>
              </>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Review Actions */}
      {!isEditing && isDraft && (
        <Card>
          <CardContent className="flex flex-col gap-4 px-6 py-5 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <p className="font-semibold">Ready to finalize this request?</p>

              <p className="mt-1 text-sm text-muted-foreground">
                {canApprove || canReject
                  ? "Make sure the digitized information matches the original document before approving."
                  : "Approval and rejection are done by a Registrar or Administrator. Your saved changes are kept on the record."}
              </p>
            </div>

            <div className="flex flex-col-reverse gap-3 sm:flex-row">
              {canReject && (
              <Button
                type="button"
                variant="outline"
                onClick={() => setRejectOpen(true)}
                disabled={Boolean(busy)}
                className="text-destructive hover:bg-destructive/5 hover:text-destructive"
              >
                <XCircle className="mr-2 size-4" />
                Reject
              </Button>
              )}

              {canApprove && (
              <Button
                type="button"
                onClick={handleApprove}
                disabled={Boolean(busy)}
                className="bg-primary text-primary-foreground hover:bg-primary/90"
              >
                <CheckCircle2 className="mr-2 size-4" />
                {busy === "approve" ? "Approving..." : "Approve"}
              </Button>
              )}
            </div>
          </CardContent>
        </Card>
      )}

      {/* Server approval problems: approval is decided only by the server */}
      <Dialog open={safeguardOpen} onOpenChange={setSafeguardOpen}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <div className="mx-auto mb-2 flex size-12 items-center justify-center rounded-full bg-amber-100 text-amber-700">
              <AlertTriangle className="size-6" />
            </div>
            <DialogTitle className="text-center text-lg font-semibold">
              Record Cannot Be Approved Yet
            </DialogTitle>
            <DialogDescription className="text-center text-sm text-muted-foreground pt-1">
              The server found <strong>{problems.length}</strong> item(s) that are
              unresolved or not yet verified.
            </DialogDescription>
          </DialogHeader>
          <div className="my-2 max-h-60 overflow-auto rounded-lg border bg-muted/40 p-3">
            <ul className="space-y-1 text-xs">
              {problems.map((p) => (
                <li key={`${p.path}-${p.reason}`}>
                  <strong>{view ? labelFor(view, p.path) : p.path}</strong> — {p.reason}
                </li>
              ))}
            </ul>
          </div>
          <DialogFooter className="gap-2 sm:gap-2">
            <Button
              type="button"
              onClick={() => {
                setSafeguardOpen(false);
                if (problems.length) jumpToRecordPath(problems[0].path);
              }}
            >
              Review Remaining Items
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Document a blank / unavailable source field */}
      <Dialog open={Boolean(blankDialog)} onOpenChange={(open) => !open && setBlankDialog(null)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Why is “{blankDialog?.label}” not transcribed?</DialogTitle>
            <DialogDescription>
              Choose the state that matches the paper. Unreadable writing is not the same as a blank
              cell. The note is stored with your name and time in the record history.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3 text-sm">
            {BLANK_REASONS.map(([kind, label, help]) => [kind, `${label} — ${help}`]).map(([kind, text]) => (
              <label key={kind} className="flex items-center gap-2">
                <input
                  type="radio"
                  name="blank-kind"
                  checked={blankDialog?.kind === kind}
                  onChange={() => setBlankDialog((d) => ({ ...d, kind }))}
                />
                {text}
              </label>
            ))}
            <Input
              placeholder="Note (required), e.g. 'LRN not used on pre-2011 records'"
              value={blankDialog?.note ?? ""}
              maxLength={400}
              onChange={(e) => setBlankDialog((d) => ({ ...d, note: e.target.value }))}
            />
          </div>
          <DialogFooter className="gap-2">
            <Button variant="outline" onClick={() => setBlankDialog(null)}>
              Cancel
            </Button>
            <Button
              disabled={!blankDialog?.note?.trim() || Boolean(busy)}
              onClick={submitBlank}
            >
              {busy === "blank" ? "Saving..." : "Save"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Rejection needs a reason (server-side requirement) */}
      <Dialog open={rejectOpen} onOpenChange={setRejectOpen}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Reject this record?</DialogTitle>
            <DialogDescription>
              A rejected record becomes read-only. The reason is stored in the
              record history.
            </DialogDescription>
          </DialogHeader>
          <Input
            placeholder="Reason (required)"
            value={rejectReason}
            maxLength={500}
            onChange={(e) => setRejectReason(e.target.value)}
          />
          <DialogFooter className="gap-2">
            <Button variant="outline" onClick={() => setRejectOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="destructive"
              disabled={!rejectReason.trim() || Boolean(busy)}
              onClick={handleReject}
            >
              {busy === "reject" ? "Rejecting..." : "Reject Record"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
};

export default ReviewPage;
