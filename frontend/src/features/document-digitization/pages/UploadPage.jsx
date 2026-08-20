import { useState } from "react";
import { useNavigate } from "react-router";
import { ArrowLeft, CheckCircle2, FileText, Upload, X } from "lucide-react";

import { Badge } from "@/shared/components/ui/badge";
import { Button } from "@/shared/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/shared/components/ui/card";
import { Separator } from "@/shared/components/ui/separator";

const UploadPage = () => {
  const navigate = useNavigate();

  const [file, setFile] = useState(null);
  const [isUploaded, setIsUploaded] = useState(false);

  // UI-only mock data
  const request = {
    name: "Maria Santos",
    lrn: "987654321098",
    academic_year: "2025-2026",
    request_id: "REQ-2026-00124",
    document: "Certificate of Enrollment",
  };

  const handleFileChange = (event) => {
    const selectedFile = event.target.files?.[0];

    if (!selectedFile) return;

    setFile(selectedFile);
    setIsUploaded(false);
  };

  const handleRemoveFile = () => {
    setFile(null);
    setIsUploaded(false);
  };

  const handleUpload = () => {
    if (!file) return;

    // UI-only upload simulation
    setIsUploaded(true);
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
          Back to Request
        </Button>

        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-xl font-semibold tracking-tight">
            Upload Form 137
          </h1>

          <Badge
            variant="secondary"
            className="bg-blue-100 text-blue-700 hover:bg-blue-100"
          >
            Processing
          </Badge>
        </div>

        <p className="text-sm text-muted-foreground">
          Upload the student's Form 137 to continue processing this request.
        </p>
      </div>

      {/* Request Information */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Request Information</CardTitle>

          <CardDescription>
            Verify the request before uploading the document.
          </CardDescription>
        </CardHeader>

        <CardContent>
          <div className="grid grid-cols-1 gap-6 sm:grid-cols-2 lg:grid-cols-4">
            <div className="space-y-1">
              <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                Requestor
              </p>

              <p className="font-semibold">{request.name}</p>
            </div>

            <div className="space-y-1">
              <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                LRN
              </p>

              <p className="font-semibold">{request.lrn}</p>
            </div>

            <div className="space-y-1">
              <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                Academic Year
              </p>

              <p className="font-semibold">{request.academic_year}</p>
            </div>

            <div className="space-y-1">
              <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                Request ID
              </p>

              <p className="font-semibold">{request.request_id}</p>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Upload Card */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Form 137 Document</CardTitle>

          <CardDescription>
            Upload a PDF or image of the student's Form 137.
          </CardDescription>
        </CardHeader>

        <CardContent className="space-y-6">
          {/* Upload Area */}
          {!file && !isUploaded && (
            <label
              htmlFor="form-137"
              className="flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed border-border bg-muted/20 px-6 py-12 text-center transition-colors hover:border-primary/50 hover:bg-primary/5"
            >
              <div className="mb-4 flex size-14 items-center justify-center rounded-full bg-primary/10 text-primary">
                <Upload className="size-6" />
              </div>

              <p className="font-semibold">Click to upload Form 137</p>

              <p className="mt-1 text-sm text-muted-foreground">
                PDF, JPG, or PNG up to 10 MB
              </p>

              <span className="mt-4 rounded-md border bg-background px-4 py-2 text-sm font-medium">
                Choose File
              </span>
              <Button
                type="button"
                variant="secondary"
                onClick={() => {
                  setFile({
                    name: "dummy-form-137.pdf",
                    size: 1024 * 1024,
                  });
                }}
                className="mt-2"
              >
                🧪 Mock File
              </Button>

              <input
                id="form-137"
                type="file"
                accept=".pdf,.jpg,.jpeg,.png"
                className="hidden"
                onChange={handleFileChange}
              />
            </label>
          )}

          {/* Selected File */}
          {file && !isUploaded && (
            <div className="rounded-xl border bg-muted/30 p-4">
              <div className="flex items-center gap-4">
                <div className="flex size-11 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
                  <FileText className="size-5" />
                </div>

                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-semibold">{file.name}</p>

                  <p className="mt-1 text-xs text-muted-foreground">
                    {(file.size / 1024 / 1024).toFixed(2)} MB
                  </p>
                </div>

                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  onClick={handleRemoveFile}
                  className="shrink-0 text-muted-foreground hover:text-destructive"
                >
                  <X className="size-4" />
                </Button>
              </div>
            </div>
          )}

          {/* Uploaded State */}
          {isUploaded && (
            <div className="rounded-xl border border-green-200 bg-green-50 p-6">
              <div className="flex items-start gap-4">
                <div className="flex size-11 shrink-0 items-center justify-center rounded-full bg-green-100 text-green-700">
                  <CheckCircle2 className="size-5" />
                </div>

                <div>
                  <p className="font-semibold text-green-800">
                    Form 137 uploaded successfully
                  </p>

                  <p className="mt-1 text-sm text-green-700">{file?.name}</p>

                  <p className="mt-2 text-sm text-green-700">
                    The document is ready for the next processing step.
                  </p>
                </div>
              </div>
            </div>
          )}

          <Separator />

          {/* Actions */}
          <div className="flex flex-col-reverse gap-3 sm:flex-row sm:justify-end">
            <Button
              type="button"
              variant="outline"
              onClick={() => navigate(-1)}
            >
              Cancel
            </Button>

            {!isUploaded ? (
              <Button
                type="button"
                disabled={!file}
                onClick={handleUpload}
                className="bg-primary text-primary-foreground hover:bg-primary/90"
              >
                <Upload className="mr-2 size-4" />
                Upload Form 137
              </Button>
            ) : (
              <Button
                type="button"
                onClick={() =>
                  navigate(`/requests/${request.request_id}/review`)
                }
                className="bg-primary text-primary-foreground hover:bg-primary/90"
              >
                Digitize
              </Button>
            )}
          </div>
        </CardContent>
      </Card>
    </div>
  );
};

export default UploadPage;
