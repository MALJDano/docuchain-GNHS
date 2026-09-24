import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router";
import {
  ArrowLeft,
  Check,
  CheckCircle2,
  Edit3,
  FileText,
  RotateCcw,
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
  const [isEditing, setIsEditing] = useState(false);
  const [reviewStatus, setReviewStatus] = useState(null);

  /*
   * Run digitization.
   *
   * This is shared by the initial request and Retry.
   */
  const runDigitization = async () => {
    if (!file) return;

    setDigitizationStatus("loading");

    try {
      const result = await digitize({
        detail: true,
        enable_hwr: true,
        image: file,
        template: "2015",
      });

      console.log("Digitization result:", result);

      setDigitizedData(result);
      setEditedData(result);
      setDigitizationStatus("success");
    } catch (error) {
      console.error("Digitization failed:", error);

      setDigitizedData(null);
      setEditedData(null);
      setDigitizationStatus("error");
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
      setDigitizationStatus("missing");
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

    try {
      const result = await digitize({
        detail: true,
        enable_hwr: true,
        image: file,
        template: "2015",
      });

      console.log("Digitization result:", result);

      setDigitizedData(result);
      setEditedData(result);
      setDigitizationStatus("success");
    } catch (error) {
      console.error("Digitization failed:", error);

      setDigitizedData(null);
      setEditedData(null);
      setDigitizationStatus("error");
    }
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

  /*
   * Original document data.
   *
   * Replace this with your actual document data when available.
   */
  const originalData = {
    name: "Maria Santos",
    lrn: "987654321098",
    birthDate: "March 15, 2008",
    sex: "Female",
    school: "Dasmarinas National High School",
    schoolYear: "2025-2026",
    gradeLevel: "Grade 10",
  };

  const fields = [
    {
      key: "name",
      label: "Student Name",
    },
    {
      key: "lrn",
      label: "LRN",
    },
    {
      key: "birthDate",
      label: "Birth Date",
    },
    {
      key: "sex",
      label: "Sex",
    },
    {
      key: "school",
      label: "School",
    },
    {
      key: "schoolYear",
      label: "School Year",
    },
    {
      key: "gradeLevel",
      label: "Grade Level",
    },
  ];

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

  const handleChange = (field, value) => {
    setEditedData((current) => ({
      ...current,
      [field]: value,
    }));
  };

  const handleApprove = () => {
    setReviewStatus("approved");
  };

  const handleReject = () => {
    setReviewStatus("rejected");
  };

  const isDifferent = (field) => {
    return originalData[field] !== digitizedData[field];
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
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
        {/* Original Document */}
        <Card className="overflow-hidden">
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
        </Card>

        {/* Digitized Data */}
        <Card>
          <CardHeader>
            <div className="flex items-start justify-between gap-4">
              <div>
                <CardTitle className="text-base">Digitized Data</CardTitle>

                <CardDescription>
                  Review and correct the information extracted from the
                  document.
                </CardDescription>
              </div>

              {!isEditing && (
                <Button variant="outline" size="sm" onClick={handleEdit}>
                  <Edit3 className="mr-2 size-4" />
                  Edit Data
                </Button>
              )}
            </div>
          </CardHeader>

          <CardContent className="space-y-5">
            {!isEditing && (
              <div className="rounded-lg border bg-muted/20 px-4 py-3">
                <p className="text-xs text-muted-foreground">
                  Fields highlighted in yellow differ from the original
                  document.
                </p>
              </div>
            )}

            <div className="space-y-5">
              {fields.map((field) => {
                const different = isDifferent(field.key);

                return (
                  <div key={field.key} className="space-y-2">
                    <div className="flex items-center justify-between gap-2">
                      <label
                        htmlFor={field.key}
                        className="text-xs font-medium uppercase tracking-wider text-muted-foreground"
                      >
                        {field.label}
                      </label>

                      {!isEditing && different && (
                        <Badge
                          variant="secondary"
                          className="bg-yellow-100 text-yellow-800 hover:bg-yellow-100"
                        >
                          Difference
                        </Badge>
                      )}
                    </div>

                    {isEditing ? (
                      <Input
                        id={field.key}
                        value={editedData?.[field.key] ?? ""}
                        onChange={(event) =>
                          handleChange(field.key, event.target.value)
                        }
                      />
                    ) : (
                      <div
                        className={`rounded-md border px-3 py-2.5 text-sm font-medium ${
                          different
                            ? "border-yellow-300 bg-yellow-50"
                            : "bg-background"
                        }`}
                      >
                        {digitizedData[field.key] ?? "—"}
                      </div>
                    )}

                    {!isEditing && different && (
                      <p className="text-xs text-muted-foreground">
                        Original:{" "}
                        <span className="font-medium text-foreground">
                          {originalData[field.key]}
                        </span>
                      </p>
                    )}
                  </div>
                );
              })}
            </div>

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
