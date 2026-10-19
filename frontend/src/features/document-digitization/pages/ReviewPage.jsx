import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router";
import {
  AlertTriangle,
  ArrowLeft,
  Check,
  CheckCircle2,
  Edit3,
  // FileText,
  RotateCcw,
  Sparkles,
  X,
  XCircle,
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
  const [restorationMode, setRestorationMode] = useState("auto");

  /*
   * Run digitization.
   *
   * This is shared by the initial request and Retry.
   */
  const runDigitization = async () => {
    if (!file) return;

    setDigitizationStatus("loading");

    try {
      const rawResult = await digitize({
        detail: true,
        enable_hwr: true,
        image: file,
        template: request?.template ?? "2015",
        mode: restorationMode,
      });

      console.log("Digitization result:", rawResult);

      if (!rawResult) {
        throw new Error("The digitization response was empty.");
      }

      setVerificationRequired(rawResult.verification_required || []);
      setRestoredFields(rawResult.restored_fields || []);

      // Map local Form 137 OCR schema to ReviewPage UI schema
      const mappedData = {
        student: {
          name: {
            surname: rawResult.student_name ? rawResult.student_name.split(",")[0]?.trim() : "",
            given_name: rawResult.student_name && rawResult.student_name.includes(",") ? rawResult.student_name.split(",")[1]?.trim() : (rawResult.student_name || ""),
            middle_name: "",
          },
          lrn: rawResult.lrn || "",
          date_of_birth: "",
          sex: "",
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
          : "Extracted locally using multi-engine Form 137 OCR."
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
   *
   * The ref prevents React StrictMode from triggering
   * the API request twice during development.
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
   *
   * We don't reload the browser because the uploaded File
   * exists inside location.state and can be lost after reload.
   */
  const handleRetry = async () => {
    if (!file || isDigitizing) return;

    resetDigitization();

    setDigitizedData(null);
    setEditedData(null);
    setIsEditing(false);
    setReviewStatus(null);
    setDigitizationStatus("loading");

    await runDigitization();
  };

  /*
   * Missing file state.
   *
   * This can happen if the user directly opens the review URL
   * or refreshes the browser.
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
   *
   * IMPORTANT:
   * Back and Retry are intentionally NOT disabled here.
   * The API request has already failed.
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

            <Button className="mt-6" onClick={() => navigate("/requests")}>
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
  };

  const handleChange = (path, value) => {
    setEditedData((current) => setNestedValue(current, path.split("."), value));
  };

  const handleApprove = () => {
    setReviewStatus("approved");
  };

  const handleReject = () => {
    setReviewStatus("rejected");
  };

  const isFieldRestored = (path) => {
    if (!restoredFields || restoredFields.length === 0) return false;
    if (path.startsWith("student.name") && restoredFields.includes("student_name")) return true;
    if (path === "student.lrn" && restoredFields.includes("lrn")) return true;
    if (path === "school.name" && restoredFields.includes("school")) return true;
    if (path.includes("school_year") && restoredFields.includes("school_year")) return true;
    if (path.includes("general_average") && restoredFields.includes("general_average")) return true;
    if (path.includes("grade_level") && restoredFields.includes("grade_level")) return true;
    return false;
  };

  const isFieldNeedsReview = (path) => {
    if (!verificationRequired || verificationRequired.length === 0) return false;
    if (path.startsWith("student.name") && verificationRequired.includes("student_name")) return true;
    if (path === "student.lrn" && verificationRequired.includes("lrn")) return true;
    if (path === "school.name" && verificationRequired.includes("school")) return true;
    if (path.includes("school_year") && verificationRequired.includes("school_year")) return true;
    if (path.includes("general_average") && verificationRequired.includes("general_average")) return true;
    if (path.includes("grade_level") && verificationRequired.includes("grade_level")) return true;
    return false;
  };

  const renderField = (label, path) => {
    const value = getNestedValue(isEditing ? editedData : digitizedData, path);
    const restored = isFieldRestored(path);
    const needsReview = isFieldNeedsReview(path);

    return (
      <div key={path} className="space-y-2">
        <div className="flex items-center justify-between">
          <label
            htmlFor={path}
            className="text-xs font-medium uppercase tracking-wider text-muted-foreground"
          >
            {label}
          </label>
          <div className="flex items-center gap-1.5">
            {restored && (
              <Badge variant="outline" className="border-amber-400 bg-amber-50 text-[10px] text-amber-700 font-medium">
                Auto-Restored
              </Badge>
            )}
            {needsReview && (
              <Badge variant="outline" className="border-red-400 bg-red-50 text-[10px] text-red-700 font-medium">
                Needs Review
              </Badge>
            )}
          </div>
        </div>
        {isEditing ? (
          <Input
            id={path}
            value={value ?? ""}
            onChange={(event) => handleChange(path, event.target.value)}
          />
        ) : (
          <div
            className={`rounded-md border bg-background px-3 py-2.5 text-sm font-medium ${
              needsReview ? "border-red-300 bg-red-50/20" : restored ? "border-amber-300 bg-amber-50/20" : ""
            }`}
          >
            {value || "—"}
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

              <p className="font-semibold">{request?.name}</p>
            </div>

            <div className="space-y-1">
              <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                LRN
              </p>

              <p className="font-semibold">{request?.lrn}</p>
            </div>

            <div className="space-y-1">
              <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                Academic Year
              </p>

              <p className="font-semibold">{request?.academic_year}</p>
            </div>

            <div className="space-y-1">
              <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                Request ID
              </p>

              <p className="font-semibold">{request?.request_id}</p>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Review Section */}
      {/* <div className="grid grid-cols-1 gap-6 xl:grid-cols-2"> */}
      <div className="grid grid-cols-1 gap-6  ">
        {/* Original Document */}
        {/* <Card className="overflow-hidden">
          <CardHeader>
            <div className="flex items-start justify-between gap-4">
              <div>
                <CardTitle className="text-base">Original Form 137</CardTitle>

                <CardDescription>
                  Uploaded document for verification.
                </CardDescription>
              </div>

              <Badge variant="outline">Original</Badge>
            </div>
          </CardHeader>

          <CardContent>
            <div className="flex min-h-[520px] items-center justify-center rounded-xl border bg-muted/20 p-6">
              <div className="w-full max-w-md rounded-lg border bg-background p-6 shadow-sm">
                <div className="mb-5 border-b pb-4 text-center">
                  <p className="text-xs font-semibold uppercase tracking-wide">
                    Department of Education
                  </p>

                  <p className="mt-1 text-lg font-bold">FORM 137</p>

                  <p className="mt-1 text-xs text-muted-foreground">
                    Learner&apos;s Permanent Academic Record
                  </p>
                </div>

                <div className="space-y-4 text-sm">
                  <div>
                    <p className="text-[10px] font-medium uppercase text-muted-foreground">
                      Name
                    </p>

                    <p className="border-b py-1 font-medium">Maria Santos</p>
                  </div>

                  <div className="grid grid-cols-2 gap-4">
                    <div>
                      <p className="text-[10px] font-medium uppercase text-muted-foreground">
                        LRN
                      </p>

                      <p className="border-b py-1 font-medium">987654321098</p>
                    </div>

                    <div>
                      <p className="text-[10px] font-medium uppercase text-muted-foreground">
                        Sex
                      </p>

                      <p className="border-b py-1 font-medium">Female</p>
                    </div>
                  </div>

                  <div>
                    <p className="text-[10px] font-medium uppercase text-muted-foreground">
                      Birth Date
                    </p>

                    <p className="border-b py-1 font-medium">March 15, 2008</p>
                  </div>

                  <div>
                    <p className="text-[10px] font-medium uppercase text-muted-foreground">
                      School
                    </p>

                    <p className="border-b py-1 font-medium">
                      Dasmarinas National High School
                    </p>
                  </div>

                  <div className="grid grid-cols-2 gap-4">
                    <div>
                      <p className="text-[10px] font-medium uppercase text-muted-foreground">
                        School Year
                      </p>

                      <p className="border-b py-1 font-medium">2025-2026</p>
                    </div>

                    <div>
                      <p className="text-[10px] font-medium uppercase text-muted-foreground">
                        Grade Level
                      </p>

                      <p className="border-b py-1 font-medium">Grade 10</p>
                    </div>
                  </div>
                </div>

                <div className="mt-8 flex items-center justify-center">
                  <div className="flex size-16 items-center justify-center rounded-full bg-muted text-muted-foreground">
                    <FileText className="size-7" />
                  </div>
                </div>

                <p className="mt-3 text-center text-xs text-muted-foreground">
                  {file.name}
                </p>
              </div>
            </div>
          </CardContent>
        </Card> */}

        {/* Digitized Data */}
        <Card>
          <CardHeader>
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <CardTitle className="text-base">Digitized Data</CardTitle>

                <CardDescription>
                  Review and correct the information extracted from the
                  document.
                </CardDescription>
              </div>

              <div className="flex items-center gap-3">
                <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
                  <span className="font-medium">Mode:</span>
                  <select
                    value={restorationMode}
                    onChange={(e) => setRestorationMode(e.target.value)}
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
            {restoredFields.length > 0 && (
              <div className="flex items-center gap-2 rounded-md border border-amber-200 bg-amber-50/70 px-3.5 py-2.5 text-xs text-amber-900">
                <Sparkles className="size-4 shrink-0 text-amber-600" />
                <span>
                  <strong>Adaptive Restoration Recovered {restoredFields.length} field(s):</strong> Directional crease shadows and paper degradation were filtered using PreP-OCR median fusion and digital restoration.
                </span>
              </div>
            )}

            {verificationRequired.length > 0 && (
              <div className="flex items-center gap-2 rounded-md border border-red-200 bg-red-50/70 px-3.5 py-2.5 text-xs text-red-900">
                <AlertTriangle className="size-4 shrink-0 text-red-600" />
                <span>
                  <strong>Manual Verification Needed:</strong> {verificationRequired.length} field(s) were flagged by domain validators. Please visually verify against the document preview before approving.
                </span>
              </div>
            )}

            {responseMessage && (
              <p className="rounded-md border bg-muted/20 px-3 py-2 text-sm text-muted-foreground">
                {responseMessage}
              </p>
            )}

            <section className="space-y-3">
              <h3 className="text-sm font-semibold">Student</h3>
              <div className="grid gap-4 sm:grid-cols-2">
                {renderField("Surname", "student.name.surname")}
                {renderField("Given Name", "student.name.given_name")}
                {renderField("Middle Name", "student.name.middle_name")}
                {renderField("LRN", "student.lrn")}
                {renderField("Date of Birth", "student.date_of_birth")}
                {renderField("Sex", "student.sex")}
              </div>
            </section>

            <Separator />

            <section className="space-y-3">
              <h3 className="text-sm font-semibold">School</h3>
              <div className="grid gap-4 sm:grid-cols-2">
                {renderField("School Name", "school.name")}
                {renderField("School ID", "school.school_id")}
                {renderField("School Year", "school.school_year")}
              </div>
            </section>

            <Separator />

            <section className="space-y-3">
              <h3 className="text-sm font-semibold">Grades</h3>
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
    </div>
  );
};

export default ReviewPage;
