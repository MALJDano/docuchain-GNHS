import { useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router";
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

const getNestedValue = (value, path) =>
  path.split(".").reduce((current, key) => current?.[key], value);

const setNestedValue = (current, path, value) => {
  const [key, ...remainingPath] = path;

  if (key === undefined) return value;

  const next = Array.isArray(current) ? [...current] : { ...current };
  const property = Array.isArray(next) ? Number(key) : key;
  next[property] = setNestedValue(current?.[property], remainingPath, value);

  return next;
};

const FIELD_DEFINITIONS = {
  student_name: {
    label: "Student Name",
    elementId: "field-student-name-surname",
  },
  lrn: { label: "LRN", elementId: "field-student-lrn" },
  school: { label: "School Name", elementId: "field-school-name" },
  school_year: { label: "School Year", elementId: "field-school-school_year" },
  grade_level: {
    label: "Grade Level",
    elementId: "field-grades-0-grade_level",
  },
  general_average: {
    label: "General Average",
    elementId: "field-grades-0-general_average",
  },
  subjects: {
    label: "Subjects Table",
    elementId: "field-grades-subjects-table",
  },
  birth_date: {
    label: "Date of Birth",
    elementId: "field-student-date_of_birth",
  },
  place_of_birth: {
    label: "Place of Birth",
    elementId: "field-student-place_of_birth",
  },
  sex: { label: "Sex", elementId: "field-student-sex" },
};

const SCHEMA_KEY_TO_ELEMENT_ID = {
  student_name: "field-student-name-surname",
  lrn: "field-student-lrn",
  school: "field-school-name",
  school_year: "field-school-school_year",
  grade_level: "field-grades-0-grade_level",
  general_average: "field-grades-0-general_average",
  subjects: "field-grades-subjects-table",
  birth_date: "field-student-date_of_birth",
  place_of_birth: "field-student-place_of_birth",
  sex: "field-student-sex",
};

const pathToSchemaKey = (path) => {
  if (path.startsWith("student.name")) return "student_name";
  if (path === "student.lrn") return "lrn";
  if (path === "student.date_of_birth") return "birth_date";
  if (path === "student.place_of_birth") return "place_of_birth";
  if (path === "student.sex") return "sex";
  if (path === "school.name") return "school";
  if (path.includes("school_year")) return "school_year";
  if (path.includes("grade_level")) return "grade_level";
  if (path.includes("general_average")) return "general_average";
  if (path.includes("subjects")) return "subjects";
  return null;
};

const getProvisionalForPath = (path, meta) => {
  if (
    !meta ||
    meta.provisional_value === null ||
    meta.provisional_value === undefined
  )
    return null;
  const val = String(meta.provisional_value);
  if (path === "student.name.surname") {
    return val.includes(",") ? val.split(",")[0].trim() : val.trim();
  }
  if (path === "student.name.given_name") {
    return val.includes(",") ? val.split(",")[1].trim() : "";
  }
  return val;
};

const ReviewPage = () => {
  const navigate = useNavigate();
  const location = useLocation();

  const { file, request } = location.state ?? {};

  const {
    mutateAsync: digitize,
    reset: resetDigitization,
    isPending: isDigitizing,
  } = useDigitize();

  const hasStartedDigitization = useRef(false);

  const [digitizationStatus, setDigitizationStatus] = useState(
    file ? "loading" : "missing",
  );

  const [digitizedData, setDigitizedData] = useState(null);
  const [editedData, setEditedData] = useState(null);
  const [responseMessage, setResponseMessage] = useState("");
  const [isEditing, setIsEditing] = useState(false);
  const [reviewStatus, setReviewStatus] = useState(null);
  const [verificationRequired, setVerificationRequired] = useState([]);
  const [restoredFields, setRestoredFields] = useState([]);
  const [fieldMetadata, setFieldMetadata] = useState({});
  const [confirmedFields, setConfirmedFields] = useState({});
  const [restorationMode, setRestorationMode] = useState("auto");

  // Interactive verification & original document preview states
  const [safeguardOpen, setSafeguardOpen] = useState(false);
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

      console.log("Digitization result:", rawResult);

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

      setVerificationRequired(rawResult.verification_required || []);
      setRestoredFields(rawResult.restored_fields || []);
      setFieldMetadata(rawResult.field_metadata || {});
      setConfirmedFields({});

      // Map local Form 137 OCR schema to ReviewPage UI schema
      const mappedData = {
        student: {
          name: {
            surname: rawResult.student_name
              ? rawResult.student_name.split(",")[0]?.trim()
              : "",
            given_name:
              rawResult.student_name && rawResult.student_name.includes(",")
                ? rawResult.student_name.split(",")[1]?.trim()
                : rawResult.student_name || "",
            middle_name: "",
          },
          lrn: rawResult.lrn || "",
          date_of_birth: rawResult.birth_date || rawResult.date_of_birth || "",
          place_of_birth: rawResult.place_of_birth || "",
          sex: rawResult.sex || "",
        },
        school: {
          name: rawResult.school || "",
          school_id: "",
          school_year: rawResult.school_year || "",
        },
        grades: [
          {
            grade_level: rawResult.grade_level || "Grade 10",
            school_year: rawResult.school_year || "",
            general_average: rawResult.general_average || "",
            subjects: (rawResult.subjects || []).map((s) => ({
              subject: s.name,
              first_quarter: "",
              second_quarter: "",
              third_quarter: "",
              fourth_quarter: "",
              final_rating: s.grade || "",
            })),
          },
        ],
        general_average: rawResult.general_average || "",
      };

      setDigitizedData(mappedData);
      setEditedData(mappedData);
      const isRestored = (rawResult.restored_fields || []).length > 0;
      setResponseMessage(
        isRestored
          ? `Extracted locally. Adaptive PreP-OCR restoration recovered ${rawResult.restored_fields.length} degraded field(s).`
          : "Extracted locally using multi-engine Form 137 OCR.",
      );
      setDigitizationStatus("success");
    } catch (error) {
      console.error("Digitization failed:", error);

      setDigitizedData(null);
      setEditedData(null);
      setDigitizationStatus("error");
    } finally {
      resetDigitization();
    }
  };

  /*
   * Start digitization once when entering the page.
   */
  useEffect(() => {
    if (!file) {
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

    setDigitizedData(null);
    setEditedData(null);
    setIsEditing(false);
    setReviewStatus(null);
    setConfirmedFields({});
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
              The uploaded Form 137 could not be found. Please return to the
              upload page and try again.
            </p>

            <Button className="mt-6" onClick={() => navigate(-1)}>
              Back to Upload
            </Button>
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
              137.
            </p>

            <div className="mt-6 flex gap-3">
              <Button
                type="button"
                variant="outline"
                onClick={() => navigate(-1)}
              >
                Back
              </Button>

              <Button type="button" onClick={handleRetry}>
                <RotateCcw className="mr-2 size-4" />
                Retry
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

            <h2 className="text-xl font-semibold">Digitizing Form 137</h2>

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
   * Review result page.
   */
  if (reviewStatus) {
    const isApproved = reviewStatus === "approved";

    return (
      <div className="flex min-h-[500px] items-center justify-center">
        <Card className="w-full max-w-lg">
          <CardContent className="flex flex-col items-center px-6 py-12 text-center">
            <div
              className={`mb-5 flex size-16 items-center justify-center ${
                isApproved
                  ? "bg-green-100 text-green-700"
                  : "bg-red-100 text-red-700"
              } rounded-full`}
            >
              {isApproved ? (
                <CheckCircle2 className="size-8" />
              ) : (
                <XCircle className="size-8" />
              )}
            </div>

            <h2 className="text-xl font-semibold">
              {isApproved ? "Request Approved" : "Request Rejected"}
            </h2>

            <p className="mt-2 max-w-sm text-sm text-muted-foreground">
              {isApproved
                ? "The digitized Form 137 data has been reviewed and approved successfully."
                : "The Form 137 request has been rejected. The request can be reviewed again if necessary."}
            </p>

            <Button
              className="mt-6"
              onClick={() => navigate("/admin/requests")}
            >
              Back to Requests
            </Button>
          </CardContent>
        </Card>
      </div>
    );
  }

  const handleEdit = () => {
    setEditedData({ ...digitizedData });
    setIsEditing(true);
  };

  const handleCancelEdit = () => {
    setEditedData({ ...digitizedData });
    setIsEditing(false);
  };

  const handleSaveChanges = () => {
    setDigitizedData({ ...editedData });
    setIsEditing(false);
    // Mark flagged fields as manually verified when registrar explicitly saves edits
    const updated = { ...confirmedFields };
    (verificationRequired || []).forEach((k) => {
      updated[k] = true;
    });
    setConfirmedFields(updated);
  };

  const handleChange = (path, value) => {
    setEditedData((current) => setNestedValue(current, path.split("."), value));
  };

  /*
   * One-click verification confirmation for a flagged provisional suggestion
   */
  const handleConfirmField = (schemaKey, path, provValue) => {
    setDigitizedData((current) => {
      let next = current;
      if (schemaKey === "student_name") {
        const full =
          fieldMetadata?.student_name?.provisional_value || provValue;
        if (typeof full === "string" && full.includes(",")) {
          const parts = full.split(",");
          next = setNestedValue(
            next,
            ["student", "name", "surname"],
            parts[0]?.trim() || "",
          );
          next = setNestedValue(
            next,
            ["student", "name", "given_name"],
            parts.slice(1).join(",")?.trim() || "",
          );
        } else {
          next = setNestedValue(next, path.split("."), provValue);
        }
      } else if (schemaKey === "general_average") {
        next = setNestedValue(next, ["general_average"], provValue);
        next = setNestedValue(
          next,
          ["grades", 0, "general_average"],
          provValue,
        );
      } else if (schemaKey === "school_year") {
        next = setNestedValue(next, ["school", "school_year"], provValue);
        next = setNestedValue(next, ["grades", 0, "school_year"], provValue);
      } else {
        next = setNestedValue(next, path.split("."), provValue);
      }
      return next;
    });

    setEditedData((current) => {
      let next = current;
      if (schemaKey === "student_name") {
        const full =
          fieldMetadata?.student_name?.provisional_value || provValue;
        if (typeof full === "string" && full.includes(",")) {
          const parts = full.split(",");
          next = setNestedValue(
            next,
            ["student", "name", "surname"],
            parts[0]?.trim() || "",
          );
          next = setNestedValue(
            next,
            ["student", "name", "given_name"],
            parts.slice(1).join(",")?.trim() || "",
          );
        } else {
          next = setNestedValue(next, path.split("."), provValue);
        }
      } else if (schemaKey === "general_average") {
        next = setNestedValue(next, ["general_average"], provValue);
        next = setNestedValue(
          next,
          ["grades", 0, "general_average"],
          provValue,
        );
      } else if (schemaKey === "school_year") {
        next = setNestedValue(next, ["school", "school_year"], provValue);
        next = setNestedValue(next, ["grades", 0, "school_year"], provValue);
      } else {
        next = setNestedValue(next, path.split("."), provValue);
      }
      return next;
    });

    setConfirmedFields((prev) => ({
      ...prev,
      [path]: true,
      ...(schemaKey ? { [schemaKey]: true } : {}),
      ...(schemaKey === "student_name"
        ? { "student.name.surname": true, "student.name.given_name": true }
        : {}),
    }));
  };

  /*
   * Jump to a specific field and switch to edit mode
   */
  const handleJumpAndEdit = (elementId) => {
    setIsEditing(true);
    setTimeout(() => {
      const el = document.getElementById(elementId);
      if (el) {
        el.scrollIntoView({ behavior: "smooth", block: "center" });
        const input = el.querySelector("input") || el;
        input.focus?.();
      }
    }, 100);
  };

  /*
   * Smooth-scroll to target field and flash highlight
   */
  const jumpToField = (schemaKey) => {
    const targetId =
      SCHEMA_KEY_TO_ELEMENT_ID[schemaKey] || `field-${schemaKey}`;
    const el = document.getElementById(targetId);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "center" });
      setHighlightedFieldId(targetId);
      setTimeout(() => {
        setHighlightedFieldId(null);
      }, 2000);
    }
  };

  /*
   * Approval with safeguard check
   */
  const handleApprove = () => {
    const unconfirmed = (verificationRequired || []).filter(
      (key) => !confirmedFields[key],
    );
    if (unconfirmed.length > 0) {
      setSafeguardOpen(true);
      return;
    }
    setReviewStatus("approved");
  };

  const handleReject = () => {
    setReviewStatus("rejected");
  };

  const isFieldRestored = (path) => {
    if (!restoredFields || restoredFields.length === 0) return false;
    if (
      path.startsWith("student.name") &&
      restoredFields.includes("student_name")
    )
      return true;
    if (path === "student.lrn" && restoredFields.includes("lrn")) return true;
    if (
      path === "student.date_of_birth" &&
      (restoredFields.includes("birth_date") ||
        restoredFields.includes("date_of_birth"))
    )
      return true;
    if (
      path === "student.place_of_birth" &&
      restoredFields.includes("place_of_birth")
    )
      return true;
    if (path === "student.sex" && restoredFields.includes("sex")) return true;
    if (path === "school.name" && restoredFields.includes("school"))
      return true;
    if (path.includes("school_year") && restoredFields.includes("school_year"))
      return true;
    if (
      path.includes("general_average") &&
      restoredFields.includes("general_average")
    )
      return true;
    if (path.includes("grade_level") && restoredFields.includes("grade_level"))
      return true;
    return false;
  };

  const isFieldNeedsReview = (path) => {
    if (!verificationRequired || verificationRequired.length === 0)
      return false;
    if (
      path.startsWith("student.name") &&
      verificationRequired.includes("student_name")
    )
      return true;
    if (path === "student.lrn") return verificationRequired.includes("lrn");
    if (path === "student.date_of_birth")
      return (
        verificationRequired.includes("birth_date") ||
        verificationRequired.includes("date_of_birth")
      );
    if (path === "student.place_of_birth")
      return verificationRequired.includes("place_of_birth");
    if (path === "student.sex") return verificationRequired.includes("sex");
    if (path === "school.name") return verificationRequired.includes("school");
    if (path.includes("school_year"))
      return verificationRequired.includes("school_year");
    if (path.includes("general_average"))
      return verificationRequired.includes("general_average");
    if (path.includes("grade_level"))
      return verificationRequired.includes("grade_level");
    return false;
  };

  const unconfirmedKeys = (verificationRequired || []).filter(
    (key) => !confirmedFields[key],
  );

  /*
   * Render a single form field with human-in-the-loop review enhancements
   */
  const renderField = (label, path) => {
    const schemaKey = pathToSchemaKey(path);
    const meta = schemaKey ? fieldMetadata?.[schemaKey] : null;
    const value = getNestedValue(isEditing ? editedData : digitizedData, path);
    const restored = meta?.restored || isFieldRestored(path);
    const needsReview = meta?.needs_review || isFieldNeedsReview(path);
    const isConfirmed = Boolean(
      confirmedFields[path] || (schemaKey && confirmedFields[schemaKey]),
    );
    const provValue = getProvisionalForPath(path, meta);

    const elementId = `field-${path.replace(/\./g, "-")}`;
    const isHighlighted =
      highlightedFieldId === elementId ||
      (schemaKey && highlightedFieldId === SCHEMA_KEY_TO_ELEMENT_ID[schemaKey]);

    return (
      <div
        id={elementId}
        key={path}
        className={`space-y-2 rounded-lg p-2.5 transition-all duration-300 ${
          isHighlighted
            ? "ring-2 ring-primary ring-offset-2 bg-primary/5"
            : needsReview && !isConfirmed
              ? "border border-dashed border-amber-300 bg-amber-50/30 dark:border-amber-700 dark:bg-amber-950/15"
              : isConfirmed && needsReview
                ? "border border-emerald-300/80 bg-emerald-50/20 dark:border-emerald-700/80"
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
            {restored && (
              <Badge
                variant="outline"
                className="border-amber-400 bg-amber-50 text-[10px] text-amber-700 font-medium"
              >
                <Sparkles className="mr-0.5 size-3 text-amber-600" />
                Auto-Restored
              </Badge>
            )}
            {needsReview && !isConfirmed && (
              <Badge
                variant="outline"
                className="border-amber-400 bg-amber-50 text-[10px] text-amber-800 font-semibold"
              >
                <AlertTriangle className="mr-0.5 size-3 text-amber-600" />
                {meta?.confidence
                  ? `Low Conf (${meta.confidence}%)`
                  : "Needs Review"}
              </Badge>
            )}
            {needsReview && isConfirmed && (
              <Badge
                variant="outline"
                className="border-emerald-400 bg-emerald-50 text-[10px] text-emerald-800 font-medium"
              >
                <CheckCircle2 className="mr-0.5 size-3 text-emerald-600" />
                Verified by Registrar
              </Badge>
            )}
          </div>
        </div>

        {isEditing ? (
          <div className="space-y-1.5">
            <Input
              id={elementId}
              value={value ?? ""}
              onChange={(event) => handleChange(path, event.target.value)}
              className="bg-background"
            />
            {provValue && provValue !== value && (
              <div className="flex items-center justify-between text-xs text-muted-foreground bg-muted/40 px-2 py-1 rounded">
                <span className="truncate">
                  Suggested:{" "}
                  <strong className="font-mono text-foreground">
                    {provValue}
                  </strong>
                </span>
                <Button
                  type="button"
                  size="xs"
                  variant="ghost"
                  className="h-5 text-[11px] text-primary"
                  onClick={() => handleChange(path, provValue)}
                >
                  Use Suggested
                </Button>
              </div>
            )}
          </div>
        ) : (
          <div>
            {needsReview && !isConfirmed ? (
              <div className="space-y-2">
                {provValue ? (
                  <div className="flex flex-col gap-1.5 rounded-md border border-amber-300 bg-amber-100/50 p-2 text-sm dark:border-amber-800 dark:bg-amber-950/40">
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5 min-w-0">
                        <span className="text-[10px] font-bold uppercase tracking-wider text-amber-800 dark:text-amber-300">
                          Suggested:
                        </span>
                        <span className="font-mono text-sm font-semibold text-foreground truncate">
                          {provValue}
                        </span>
                      </div>
                      <div className="flex items-center gap-1.5 shrink-0">
                        <Button
                          type="button"
                          size="xs"
                          className="bg-emerald-600 hover:bg-emerald-700 text-white font-medium shadow-2xs"
                          onClick={() =>
                            handleConfirmField(schemaKey, path, provValue)
                          }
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
                    {meta?.reason && (
                      <p className="text-[11px] text-amber-800/90 dark:text-amber-300/90">
                        Reason: {meta.reason}
                      </p>
                    )}
                  </div>
                ) : (
                  <div className="flex items-center justify-between rounded-md border border-dashed border-muted-foreground/30 bg-muted/20 px-3 py-2 text-sm">
                    <span className="text-xs text-muted-foreground italic">
                      No value detected — manual input required
                    </span>
                    <Button
                      type="button"
                      size="xs"
                      variant="outline"
                      onClick={() => handleJumpAndEdit(elementId)}
                    >
                      <Edit3 className="mr-1 size-3" /> Enter Manually
                    </Button>
                  </div>
                )}
              </div>
            ) : (
              <div
                className={`rounded-md border bg-background px-3 py-2.5 text-sm font-medium flex items-center justify-between ${
                  isConfirmed && needsReview
                    ? "border-emerald-300/70 bg-emerald-50/20 text-emerald-950 dark:text-emerald-200"
                    : restored
                      ? "border-amber-300 bg-amber-50/20"
                      : ""
                }`}
              >
                <span>{value || "—"}</span>
                {isConfirmed && needsReview && (
                  <span className="text-[11px] font-normal text-emerald-700 dark:text-emerald-400">
                    Confirmed
                  </span>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    );
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="space-y-2">
        <Button
          variant="ghost"
          size="sm"
          onClick={() => navigate(-1)}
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
            className="bg-blue-100 text-blue-700 hover:bg-blue-100"
          >
            Processing
          </Badge>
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
                  <span>Original Form 137</span>
                  <Badge variant="outline" className="text-[10px] font-normal">
                    Template {detectedTemplateEra || request?.template || "Auto"}
                  </Badge>
                </CardTitle>
                <CardDescription className="text-xs">
                  Cross-reference digitized data with original scan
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

          <CardContent className="p-0 overflow-auto bg-muted/30 min-h-[460px] max-h-[calc(100vh-220px)] flex items-start justify-center">
            {backendPreviewUri || (previewUrl && !blobPreviewFailed) ? (
              <div className="p-4 flex items-center justify-center w-full transition-transform duration-150 origin-top">
                <img
                  src={backendPreviewUri || previewUrl}
                  alt="Original Form 137"
                  onError={() => {
                    if (!backendPreviewUri) {
                      setBlobPreviewFailed(true);
                    }
                  }}
                  style={{
                    transform: `scale(${zoomLevel / 100})`,
                    transformOrigin: "top center",
                  }}
                  className="rounded border bg-white shadow-md max-w-full object-contain transition-transform duration-150"
                />
              </div>
            ) : (
              <div className="flex flex-col items-center justify-center p-12 text-center text-muted-foreground">
                <FileText className="size-12 mb-3 text-muted-foreground/50" />
                <p className="text-sm font-medium">Document Preview</p>
                <p className="text-xs mt-1 text-muted-foreground">
                  {file?.name || "Uploaded file"}
                </p>
              </div>
            )}
          </CardContent>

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
                <CardTitle className="text-base">Digitized Data</CardTitle>

                <CardDescription>
                  Review and verify extracted information against the original
                  document.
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
                    disabled={isDigitizing}
                  >
                    <option value="auto">Auto Adaptive</option>
                    <option value="deep">Always Deep</option>
                    <option value="standard">Standard Only</option>
                  </select>
                </div>

                {!isEditing && (
                  <Button variant="outline" size="sm" onClick={handleEdit}>
                    <Edit3 className="mr-2 size-4" />
                    Edit Data
                  </Button>
                )}
              </div>
            </div>
          </CardHeader>

          <CardContent className="space-y-5">
            {/* Interactive Verification Checklist Banner */}
            {unconfirmedKeys.length > 0 ? (
              <div className="flex flex-col gap-2.5 rounded-lg border border-amber-300 bg-amber-50/80 p-3.5 text-amber-950 dark:border-amber-800 dark:bg-amber-950/30 dark:text-amber-200">
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-start gap-2.5">
                    <ShieldAlert className="size-5 shrink-0 text-amber-600 dark:text-amber-400 mt-0.5" />
                    <div>
                      <h4 className="text-sm font-semibold text-amber-900 dark:text-amber-200">
                        {unconfirmedKeys.length} Field(s) Require Registrar
                        Verification
                      </h4>
                      <p className="text-xs text-amber-800/90 dark:text-amber-300/90 mt-0.5">
                        OCR confidence or historical form degradation requires
                        manual review against the document preview on the left.
                      </p>
                    </div>
                  </div>

                  <Button
                    size="xs"
                    className="bg-amber-600 hover:bg-amber-700 text-white shrink-0 font-medium shadow-2xs"
                    onClick={() => jumpToField(unconfirmedKeys[0])}
                  >
                    Jump to Next
                  </Button>
                </div>

                <div className="flex flex-wrap items-center gap-1.5 pt-1 border-t border-amber-200/80 dark:border-amber-900/60">
                  <span className="text-[11px] font-medium text-amber-800 dark:text-amber-300 mr-1">
                    Pending fields:
                  </span>
                  {unconfirmedKeys.map((key) => (
                    <Button
                      key={key}
                      size="xs"
                      variant="outline"
                      className="h-6 text-[11px] border-amber-300 bg-amber-100/70 hover:bg-amber-200 text-amber-900 font-medium"
                      onClick={() => jumpToField(key)}
                    >
                      {FIELD_DEFINITIONS[key]?.label || key} →
                    </Button>
                  ))}
                </div>
              </div>
            ) : verificationRequired.length > 0 ? (
              <div className="flex items-center gap-2.5 rounded-lg border border-emerald-300 bg-emerald-50/80 p-3 text-emerald-950 dark:border-emerald-800 dark:bg-emerald-950/30 dark:text-emerald-200">
                <CheckCircle2 className="size-5 shrink-0 text-emerald-600 dark:text-emerald-400" />
                <div className="text-xs">
                  <strong className="font-semibold text-emerald-900 dark:text-emerald-200">
                    All Flagged Fields Verified:
                  </strong>{" "}
                  All {verificationRequired.length} flagged fields have been
                  confirmed or corrected by the registrar.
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
                {renderField("Surname", "student.name.surname")}
                {renderField("Given Name", "student.name.given_name")}
                {renderField("Middle Name", "student.name.middle_name")}
                {renderField("LRN", "student.lrn")}
                {renderField("Date of Birth", "student.date_of_birth")}
                {renderField("Place of Birth", "student.place_of_birth")}
                {renderField("Sex", "student.sex")}
              </div>
            </section>

            <Separator />

            {/* School Section */}
            <section className="space-y-3">
              <h3 className="text-sm font-semibold">School</h3>
              <div className="grid gap-4 sm:grid-cols-2">
                {renderField("School Name", "school.name")}
                {renderField("School ID", "school.school_id")}
                {renderField("School Year", "school.school_year")}
              </div>
            </section>

            <Separator />

            {/* Grades Section */}
            <section className="space-y-3" id="field-grades-subjects-table">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold">Grades</h3>
                {verificationRequired.includes("subjects") &&
                  !confirmedFields["subjects"] && (
                    <Badge
                      variant="outline"
                      className="border-amber-400 bg-amber-50 text-[10px] text-amber-800 font-semibold"
                    >
                      <AlertTriangle className="mr-0.5 size-3 text-amber-600" />
                      Subjects Table Needs Verification
                    </Badge>
                  )}
              </div>

              {(digitizedData.grades ?? []).map((grade, gradeIndex) => (
                <div
                  key={`${grade.grade_level ?? "grade"}-${gradeIndex}`}
                  className="space-y-4 border-t pt-4 first:border-t-0 first:pt-0"
                >
                  <div className="grid gap-4 sm:grid-cols-2">
                    {renderField(
                      "Grade Level",
                      `grades.${gradeIndex}.grade_level`,
                    )}
                    {renderField(
                      "School Year",
                      `grades.${gradeIndex}.school_year`,
                    )}
                    {renderField(
                      "General Average",
                      `grades.${gradeIndex}.general_average`,
                    )}
                  </div>

                  <div className="overflow-x-auto">
                    <table className="w-full min-w-[760px] border-collapse text-left text-sm">
                      <thead>
                        <tr className="border-b text-xs text-muted-foreground">
                          <th className="p-2 font-medium">Subject</th>
                          <th className="p-2 font-medium">1st Quarter</th>
                          <th className="p-2 font-medium">2nd Quarter</th>
                          <th className="p-2 font-medium">3rd Quarter</th>
                          <th className="p-2 font-medium">4th Quarter</th>
                          <th className="p-2 font-medium">Final Rating</th>
                        </tr>
                      </thead>
                      <tbody>
                        {(grade.subjects ?? []).map((subject, subjectIndex) => {
                          const subjectPath = `grades.${gradeIndex}.subjects.${subjectIndex}`;

                          return (
                            <tr
                              key={`${subject.subject ?? "subject"}-${subjectIndex}`}
                              className="border-b last:border-0"
                            >
                              {[
                                ["subject", "Subject"],
                                ["first_quarter", "1st Quarter"],
                                ["second_quarter", "2nd Quarter"],
                                ["third_quarter", "3rd Quarter"],
                                ["fourth_quarter", "4th Quarter"],
                                ["final_rating", "Final Rating"],
                              ].map(([key, label]) => (
                                <td key={key} className="p-2">
                                  {isEditing ? (
                                    <Input
                                      aria-label={`${label} for ${subject.subject ?? "subject"}`}
                                      value={
                                        getNestedValue(
                                          editedData,
                                          `${subjectPath}.${key}`,
                                        ) ?? ""
                                      }
                                      onChange={(event) =>
                                        handleChange(
                                          `${subjectPath}.${key}`,
                                          event.target.value,
                                        )
                                      }
                                    />
                                  ) : (
                                    getNestedValue(
                                      digitizedData,
                                      `${subjectPath}.${key}`,
                                    ) || "—"
                                  )}
                                </td>
                              ))}
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              ))}
              {digitizedData.grades?.length === 0 && (
                <p className="text-sm text-muted-foreground">
                  No grade records returned.
                </p>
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

                  <Button type="button" onClick={handleSaveChanges}>
                    <Check className="mr-2 size-4" />
                    Save Changes
                  </Button>
                </div>
              </>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Review Actions */}
      {!isEditing && (
        <Card>
          <CardContent className="flex flex-col gap-4 px-6 py-5 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <p className="font-semibold">Ready to finalize this request?</p>

              <p className="mt-1 text-sm text-muted-foreground">
                Make sure the digitized information matches the original
                document before approving.
              </p>
            </div>

            <div className="flex flex-col-reverse gap-3 sm:flex-row">
              <Button
                type="button"
                variant="outline"
                onClick={handleReject}
                className="text-destructive hover:bg-destructive/5 hover:text-destructive"
              >
                <XCircle className="mr-2 size-4" />
                Reject
              </Button>

              <Button
                type="button"
                onClick={handleApprove}
                className="bg-primary text-primary-foreground hover:bg-primary/90"
              >
                <CheckCircle2 className="mr-2 size-4" />
                Approve
              </Button>
            </div>
          </CardContent>
        </Card>
      )}

      {/* Safeguard Dialog for Unverified Flagged Fields */}
      <Dialog open={safeguardOpen} onOpenChange={setSafeguardOpen}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <div className="mx-auto mb-2 flex size-12 items-center justify-center rounded-full bg-amber-100 text-amber-700">
              <AlertTriangle className="size-6" />
            </div>
            <DialogTitle className="text-center text-lg font-semibold">
              Unverified Fields Remaining
            </DialogTitle>
            <DialogDescription className="text-center text-sm text-muted-foreground pt-1">
              There are still <strong>{unconfirmedKeys.length}</strong> field(s)
              with low OCR confidence or validation warnings that have not been
              confirmed against the original Form 137.
            </DialogDescription>
          </DialogHeader>

          <div className="my-2 rounded-lg border bg-muted/40 p-3 space-y-2">
            <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              Pending Verification:
            </p>
            <div className="flex flex-wrap gap-1.5">
              {unconfirmedKeys.map((key) => (
                <Badge
                  key={key}
                  variant="outline"
                  className="border-amber-300 bg-amber-50 text-amber-900 text-xs"
                >
                  {FIELD_DEFINITIONS[key]?.label || key}
                </Badge>
              ))}
            </div>
          </div>

          <DialogFooter className="gap-2 sm:gap-2">
            <Button
              type="button"
              variant="outline"
              onClick={() => {
                setSafeguardOpen(false);
                if (unconfirmedKeys.length > 0) {
                  jumpToField(unconfirmedKeys[0]);
                }
              }}
            >
              Review Remaining Fields
            </Button>
            <Button
              type="button"
              className="bg-amber-600 hover:bg-amber-700 text-white"
              onClick={() => {
                setSafeguardOpen(false);
                setReviewStatus("approved");
              }}
            >
              Approve Anyway
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
};

export default ReviewPage;
