import { useNavigate, useParams } from "react-router";
import { ArrowLeft, Check, Clock3 } from "lucide-react";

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
import { useRequests } from "../hooks/useRequests";

const RequestDetails = () => {
  const navigate = useNavigate();
  const { id } = useParams();

  const { data: requests } = useRequests();

  const request = requests?.find((req) => req._id === id);

  // UI-only mock data
  // const request = {
  //   name: "Maria Santos",
  //   lrn: "987654321098",
  //   academic_year: "2025-2026",
  //   purpose: "Employment",
  //   status: "Pending",
  //   submitted_at: "August 20, 2026",
  //   request_id: "REQ-2026-00124",
  //   document: "Certificate of Enrollment",
  //   email: "maria.santos@example.com",
  //   contact: "0917 123 4567",
  //   remarks: "Request submitted for employment requirements.",
  // };

  const statusVariants = {
    Approved: "bg-green-100 text-green-700 hover:bg-green-100",
    Pending: "bg-yellow-100 text-yellow-700 hover:bg-yellow-100",
    Released: "bg-emerald-100 text-emerald-700 hover:bg-emerald-100",
    Processing: "bg-blue-100 text-blue-700 hover:bg-blue-100",
    Rejected: "bg-red-100 text-red-700 hover:bg-red-100",
  };

  const initials = request.name
    .split(" ")
    .map((word) => word[0])
    .join("")
    .slice(0, 2);

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="space-y-2">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => navigate(-1)}
            className="-ml-2 text-muted-foreground hover:text-primary"
          >
            <ArrowLeft className="mr-2 size-4" />
            Back to Requests
          </Button>

          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-xl font-semibold tracking-tight">
              Request Details
            </h1>

            <Badge
              variant="secondary"
              className={statusVariants[request.status]}
            >
              {request.status}
            </Badge>
          </div>

          <p className="text-sm text-muted-foreground">
            Review and manage the submitted document request.
          </p>
        </div>

        <div className="sm:text-right">
          <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
            Request ID
          </p>

          <p className="mt-1 font-semibold text-foreground">
            {request.request_id}
          </p>
        </div>
      </div>

      {/* Request Summary */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Request Summary</CardTitle>
          <CardDescription>
            Basic information about this document request.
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
                Submitted
              </p>
              <p className="font-semibold">{request.submitted_at}</p>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Main Content */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {/* Left Column */}
        <div className="space-y-6 lg:col-span-2">
          {/* Document Request */}
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Document Request</CardTitle>
              <CardDescription>
                Details of the requested document.
              </CardDescription>
            </CardHeader>

            <CardContent className="space-y-6">
              <div className="space-y-1">
                <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                  Document
                </p>

                <p className="text-base font-semibold">{request.document}</p>
              </div>

              <div className="grid grid-cols-1 gap-6 sm:grid-cols-2">
                <div className="space-y-1">
                  <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                    Purpose
                  </p>

                  <p className="font-medium">{request.purpose}</p>
                </div>

                <div className="space-y-1">
                  <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                    Academic Year
                  </p>

                  <p className="font-medium">{request.academic_year}</p>
                </div>
              </div>

              <Separator />

              <div className="space-y-2">
                <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                  Remarks
                </p>

                <div className="rounded-lg bg-muted/50 p-4 text-sm leading-6 text-muted-foreground">
                  {request.remarks}
                </div>
              </div>
            </CardContent>
          </Card>

          {/* Timeline */}
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Request Timeline</CardTitle>
              <CardDescription>
                Current progress of the request.
              </CardDescription>
            </CardHeader>

            <CardContent>
              <div className="relative space-y-6">
                {/* Submitted */}
                <div className="flex gap-4">
                  <div className="relative flex flex-col items-center">
                    <div className="flex size-8 items-center justify-center rounded-full bg-primary/10 text-primary">
                      <Check className="size-4" />
                    </div>

                    <div className="absolute top-8 h-10 w-px bg-border" />
                  </div>

                  <div className="space-y-1">
                    <p className="font-semibold">Request Submitted</p>

                    <p className="text-sm text-muted-foreground">
                      August 20, 2026 · 9:42 AM
                    </p>
                  </div>
                </div>

                {/* Pending */}
                <div className="flex gap-4">
                  <div className="flex size-8 items-center justify-center rounded-full bg-yellow-100 text-yellow-700">
                    <Clock3 className="size-4" />
                  </div>

                  <div className="space-y-1">
                    <p className="font-semibold">Pending Review</p>

                    <p className="text-sm text-muted-foreground">
                      Awaiting staff validation and approval.
                    </p>
                  </div>
                </div>
              </div>
            </CardContent>
          </Card>
        </div>

        {/* Right Column */}
        <div className="space-y-6">
          {/* Requestor */}
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Requestor Information</CardTitle>
            </CardHeader>

            <CardContent className="space-y-5">
              <div className="flex items-center gap-4">
                <div className="flex size-12 shrink-0 items-center justify-center rounded-full bg-primary/10 text-lg font-bold text-primary">
                  {initials}
                </div>

                <div className="min-w-0">
                  <p className="font-semibold">{request.name}</p>

                  <p className="text-sm text-muted-foreground">
                    Student / Requestor
                  </p>
                </div>
              </div>

              <Separator />

              <div className="space-y-1">
                <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                  Email
                </p>

                <p className="break-all text-sm">{request.email}</p>
              </div>

              <div className="space-y-1">
                <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                  Contact Number
                </p>

                <p className="text-sm">{request.contact}</p>
              </div>

              <div className="space-y-1">
                <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                  LRN
                </p>

                <p className="text-sm font-medium">{request.lrn}</p>
              </div>
            </CardContent>
          </Card>

          {/* Actions */}
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Request Actions</CardTitle>
              <CardDescription>
                Manage the current request status.
              </CardDescription>
            </CardHeader>

            <CardContent>
              <Button
                type="button"
                className="w-full bg-primary text-primary-foreground hover:bg-primary/90"
                onClick={() =>
                  navigate(`/admin/requests/${request._id}/upload`)
                }
              >
                Mark as Processing
              </Button>
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
};

export default RequestDetails;
