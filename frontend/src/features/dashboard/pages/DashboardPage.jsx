// function Dashboard() {
//   const dashboardItems = [1, 2, 3, 4];

//   return (
//     <div className="h-full">
//       <div className="grid gap-4.5">
//         {/* Intro */}
//         <div className="">
//           <h1 className="m-0 text-[22px] font-semibold text-[#2a2a2a]">
//             Welcome Bonjing,
//           </h1>

//           <p className="mt-1.5 mb-0 text-[13px] text-[#7c7c7c]">
//             Manage Files and Requests
//           </p>
//         </div>

//         {/* Top row cards */}
//         <div className="grid grid-cols-1 gap-4 min-[981px]:grid-cols-4 max-[980px]:grid-cols-2">
//           {dashboardItems.map((x) => (
//             <div
//               key={x}
//               className="h-23 rounded-[6px] bg-white shadow-[0_2px_10px_rgba(0,0,0,0.08)]"
//             />
//           ))}
//         </div>

//         {/* Second row */}
//         <div className="grid items-start gap-4 min-[981px]:grid-cols-[1.3fr_0.7fr] max-[980px]:grid-cols-1">
//           {/* Search panel */}
//           <div className="min-h-82.5 rounded-[6px] bg-white p-3.5 shadow-[0_2px_10px_rgba(0,0,0,0.08)]">
//             <div className="flex items-center gap-2.5 rounded-[6px] bg-[#cfecc9] px-3.5 py-2.5">
//               <input
//                 type="text"
//                 placeholder="Search"
//                 className="w-full border-none bg-transparent text-[14px] outline-none"
//               />

//               <span className="opacity-70">Q</span>
//             </div>

//             <div className="mt-3 h-62.5 rounded-[6px] bg-white" />
//           </div>

//           {/* Notification panel */}
//           <div className="min-h-82.5 rounded-[6px] bg-white p-3.5 shadow-[0_2px_10px_rgba(0,0,0,0.08)]" />
//         </div>
//       </div>
//     </div>
//   );
// }

// export default Dashboard;

import { useNavigate } from "react-router";
import {
  ArrowRight,
  CheckCircle2,
  Clock3,
  FileCheck2,
  FileText,
  LoaderCircle,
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
import { Separator } from "@/shared/components/ui/separator";
import { useMe } from "@/features/account-management/hooks/useAuth";

const DashboardPage = () => {
  const navigate = useNavigate();

  const { data: me } = useMe();

  console.log(me);

  // UI-only mock data
  const stats = {
    pending: 18,
    processing: 12,
    digitized: 98,
    completed: 98,
    totalRequests: 128,
    activeAccounts: 8,
    staffAccounts: 6,
    adminAccounts: 2,
    approvedDocuments: 91,
    documentsThisWeek: 7,
  };

  const pendingRequests = [
    {
      id: "REQ-2026-00124",
      name: "Maria Santos",
      lrn: "987654321098",
      document: "Certificate of Enrollment",
      submitted: "Submitted today",
    },
    {
      id: "REQ-2026-00121",
      name: "Carlos Reyes",
      lrn: "789012345678",
      document: "Certificate of Enrollment",
      submitted: "Submitted Aug 17",
    },
    {
      id: "REQ-2026-00119",
      name: "Sofia Garcia",
      lrn: "345678901234",
      document: "Certificate of Enrollment",
      submitted: "Submitted Aug 15",
    },
    {
      id: "REQ-2026-00118",
      name: "Daniel Cruz",
      lrn: "567890123456",
      document: "Certificate of Enrollment",
      submitted: "Submitted Aug 14",
    },
  ];

  const recentDocuments = [
    {
      id: "DOC-2026-00124",
      name: "Maria Santos",
      lrn: "987654321098",
      date: "Aug 20, 2026",
    },
    {
      id: "DOC-2026-00123",
      name: "Juan Dela Cruz",
      lrn: "123456789012",
      date: "Aug 19, 2026",
    },
    {
      id: "DOC-2026-00122",
      name: "Ana Santos",
      lrn: "456789012345",
      date: "Aug 18, 2026",
    },
  ];

  const getInitials = (name) => {
    return name
      .split(" ")
      .map((word) => word[0])
      .join("")
      .slice(0, 2)
      .toUpperCase();
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-1 sm:flex-row sm:items-end sm:justify-between">
        <div className="space-y-2">
          <h1 className="text-xl font-semibold tracking-tight">Dashboard</h1>

          <p className="mt-1 text-sm text-muted-foreground">
            Form 137 processing overview
          </p>
        </div>

        <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
          August 20, 2026
        </p>
      </div>

      {/* Compact Metrics */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {/* Pending */}
        <Card className="overflow-hidden">
          <CardContent className="p-4">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                  Pending
                </p>

                <p className="mt-2 text-2xl font-semibold tracking-tight">
                  {stats.pending}
                </p>

                <p className="mt-1 text-xs text-muted-foreground">
                  Need review
                </p>
              </div>

              <div className="flex size-8 items-center justify-center rounded-md bg-yellow-100 text-yellow-700">
                <Clock3 className="size-4" />
              </div>
            </div>

            <button
              type="button"
              onClick={() => navigate("/admin/requests")}
              className="mt-3 flex items-center text-xs font-medium text-primary hover:underline"
            >
              Review
              <ArrowRight className="ml-1 size-3.5" />
            </button>
          </CardContent>
        </Card>

        {/* Processing */}
        <Card className="overflow-hidden">
          <CardContent className="p-4">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                  Processing
                </p>

                <p className="mt-2 text-2xl font-semibold tracking-tight">
                  {stats.processing}
                </p>

                <p className="mt-1 text-xs text-muted-foreground">
                  In progress
                </p>
              </div>

              <div className="flex size-8 items-center justify-center rounded-md bg-blue-100 text-blue-700">
                <LoaderCircle className="size-4" />
              </div>
            </div>

            <button
              type="button"
              onClick={() => navigate("/admin/requests")}
              className="mt-3 flex items-center text-xs font-medium text-primary hover:underline"
            >
              View
              <ArrowRight className="ml-1 size-3.5" />
            </button>
          </CardContent>
        </Card>

        {/* Digitized */}
        <Card className="overflow-hidden">
          <CardContent className="p-4">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                  Digitized
                </p>

                <p className="mt-2 text-2xl font-semibold tracking-tight">
                  {stats.digitized}
                </p>

                <p className="mt-1 text-xs text-muted-foreground">
                  Form 137 records
                </p>
              </div>

              <div className="flex size-8 items-center justify-center rounded-md bg-green-100 text-green-700">
                <FileCheck2 className="size-4" />
              </div>
            </div>

            <button
              type="button"
              onClick={() => navigate("/admin/documents")}
              className="mt-3 flex items-center text-xs font-medium text-primary hover:underline"
            >
              Documents
              <ArrowRight className="ml-1 size-3.5" />
            </button>
          </CardContent>
        </Card>

        {/* Completed */}
        <Card className="overflow-hidden">
          <CardContent className="p-4">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                  Completed
                </p>

                <p className="mt-2 text-2xl font-semibold tracking-tight">
                  {stats.completed}
                </p>

                <p className="mt-1 text-xs text-muted-foreground">
                  {Math.round((stats.completed / stats.totalRequests) * 100)}%
                  of requests
                </p>
              </div>

              <div className="flex size-8 items-center justify-center rounded-md bg-primary/10 text-primary">
                <CheckCircle2 className="size-4" />
              </div>
            </div>

            <button
              type="button"
              onClick={() => navigate("/admin/requests")}
              className="mt-3 flex items-center text-xs font-medium text-primary hover:underline"
            >
              View
              <ArrowRight className="ml-1 size-3.5" />
            </button>
          </CardContent>
        </Card>
      </div>

      {/* Requests To Review */}
      <Card className="overflow-hidden">
        <CardHeader className="pb-3">
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <CardTitle className="text-base">Requests to Review</CardTitle>

              <CardDescription>
                Documents waiting for validation.
              </CardDescription>
            </div>

            <Button
              variant="ghost"
              size="sm"
              onClick={() => navigate("/admin/requests")}
            >
              {stats.pending} Pending
              <ArrowRight className="ml-2 size-4" />
            </Button>
          </div>
        </CardHeader>

        <CardContent className="p-0">
          <div className="divide-y">
            {pendingRequests.map((request) => (
              <div
                key={request.id}
                className="flex flex-col gap-3 px-5 py-4 transition-colors hover:bg-muted/30 sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="flex min-w-0 items-center gap-3">
                  <div className="flex size-9 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-bold text-primary">
                    {getInitials(request.name)}
                  </div>

                  <div className="min-w-0">
                    <p className="truncate text-sm font-semibold">
                      {request.name}
                    </p>

                    <p className="truncate text-xs text-muted-foreground">
                      {request.id} · {request.document}
                    </p>
                  </div>
                </div>

                <div className="flex items-center justify-between gap-3 sm:justify-end">
                  <p className="hidden text-xs text-muted-foreground md:block">
                    {request.submitted}
                  </p>

                  <Badge
                    variant="secondary"
                    className="bg-yellow-100 text-yellow-700 hover:bg-yellow-100"
                  >
                    Pending
                  </Badge>

                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => navigate(`/admin/requests/${request.id}`)}
                  >
                    Review
                    <ArrowRight className="ml-2 size-4" />
                  </Button>
                </div>
              </div>
            ))}
          </div>

          <div className="border-t px-5 py-3">
            <Button
              variant="ghost"
              size="sm"
              className="w-full"
              onClick={() => navigate("/admin/requests")}
            >
              View All Requests
              <ArrowRight className="ml-2 size-4" />
            </Button>
          </div>
        </CardContent>
      </Card>

      {/* Bottom Content */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {/* Recent Form 137 */}
        <Card>
          <CardHeader className="pb-3">
            <div className="flex items-start justify-between gap-3">
              <div>
                <CardTitle className="text-base">Recent Form 137</CardTitle>

                <CardDescription>
                  Latest digitized student records.
                </CardDescription>
              </div>

              <Button
                variant="ghost"
                size="sm"
                onClick={() => navigate("/admin/documents")}
              >
                View All
              </Button>
            </div>
          </CardHeader>

          <CardContent className="pt-0">
            <div className="divide-y">
              {recentDocuments.map((document) => (
                <button
                  key={document.id}
                  type="button"
                  onClick={() => navigate("/admin/documents")}
                  className="flex w-full items-center gap-3 py-3 text-left transition-colors hover:bg-muted/30"
                >
                  <div className="flex size-9 shrink-0 items-center justify-center rounded-md bg-primary/10 text-primary">
                    <FileText className="size-4" />
                  </div>

                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium">
                      {document.name}
                    </p>

                    <p className="truncate text-xs text-muted-foreground">
                      LRN {document.lrn}
                    </p>
                  </div>

                  <div className="hidden text-right sm:block">
                    <Badge
                      variant="secondary"
                      className="bg-green-100 text-green-700 hover:bg-green-100"
                    >
                      Verified
                    </Badge>

                    <p className="mt-1 text-[11px] text-muted-foreground">
                      {document.date}
                    </p>
                  </div>

                  <ArrowRight className="size-4 shrink-0 text-muted-foreground" />
                </button>
              ))}
            </div>

            <Separator />

            <Button
              variant="ghost"
              size="sm"
              className="mt-2 w-full"
              onClick={() => navigate("/admin/documents")}
            >
              View All Documents
              <ArrowRight className="ml-2 size-4" />
            </Button>
          </CardContent>
        </Card>

        {/* System Snapshot */}
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-base">System Snapshot</CardTitle>

            <CardDescription>
              Current system activity at a glance.
            </CardDescription>
          </CardHeader>

          <CardContent className="pt-0">
            <div className="divide-y">
              {/* Requests */}
              <div className="py-4 first:pt-0">
                <div className="mb-3 flex items-center justify-between">
                  <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                    Requests
                  </p>

                  <button
                    type="button"
                    onClick={() => navigate("/admin/requests")}
                    className="text-xs font-medium text-primary hover:underline"
                  >
                    View
                  </button>
                </div>

                <div className="grid grid-cols-4 gap-3">
                  <div>
                    <p className="text-lg font-semibold">{stats.pending}</p>
                    <p className="text-[11px] text-muted-foreground">Pending</p>
                  </div>

                  <div>
                    <p className="text-lg font-semibold">{stats.processing}</p>
                    <p className="text-[11px] text-muted-foreground">
                      Processing
                    </p>
                  </div>

                  <div>
                    <p className="text-lg font-semibold">{stats.completed}</p>
                    <p className="text-[11px] text-muted-foreground">
                      Completed
                    </p>
                  </div>

                  <div>
                    <p className="text-lg font-semibold">
                      {stats.totalRequests}
                    </p>
                    <p className="text-[11px] text-muted-foreground">Total</p>
                  </div>
                </div>
              </div>

              {/* Accounts */}
              <div className="py-4">
                <div className="mb-3 flex items-center justify-between">
                  <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                    Accounts
                  </p>

                  <button
                    type="button"
                    onClick={() => navigate("/admin/accounts")}
                    className="text-xs font-medium text-primary hover:underline"
                  >
                    Manage
                  </button>
                </div>

                <div className="flex items-center gap-8">
                  <div>
                    <p className="text-lg font-semibold">
                      {stats.activeAccounts}
                    </p>
                    <p className="text-[11px] text-muted-foreground">Active</p>
                  </div>

                  <div>
                    <p className="text-lg font-semibold">
                      {stats.staffAccounts}
                    </p>
                    <p className="text-[11px] text-muted-foreground">Staff</p>
                  </div>

                  <div>
                    <p className="text-lg font-semibold">
                      {stats.adminAccounts}
                    </p>
                    <p className="text-[11px] text-muted-foreground">Admin</p>
                  </div>
                </div>
              </div>

              {/* Documents */}
              <div className="py-4 pb-0">
                <div className="mb-3 flex items-center justify-between">
                  <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                    Documents
                  </p>

                  <button
                    type="button"
                    onClick={() => navigate("/admin/documents")}
                    className="text-xs font-medium text-primary hover:underline"
                  >
                    Open
                  </button>
                </div>

                <div className="flex items-center gap-8">
                  <div>
                    <p className="text-lg font-semibold">{stats.digitized}</p>
                    <p className="text-[11px] text-muted-foreground">
                      Digitized
                    </p>
                  </div>

                  <div>
                    <p className="text-lg font-semibold">
                      {stats.approvedDocuments}
                    </p>
                    <p className="text-[11px] text-muted-foreground">
                      Approved
                    </p>
                  </div>

                  <div>
                    <p className="text-lg font-semibold">
                      {stats.documentsThisWeek}
                    </p>
                    <p className="text-[11px] text-muted-foreground">
                      This week
                    </p>
                  </div>
                </div>
              </div>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
};

export default DashboardPage;
