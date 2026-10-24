import { useMemo, useState } from "react";
import { useNavigate } from "react-router";
import {
  ChevronLeft,
  ChevronRight,
  Download,
  FileCheck2,
  FileText,
  Search,
  X,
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
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/shared/components/ui/dialog";

const DocumentsPage = () => {
  const navigate = useNavigate();

  const [search, setSearch] = useState("");
  const [academicYear, setAcademicYear] = useState("All");
  const [selectedDocument, setSelectedDocument] = useState(null);

  // UI-only mock data
  const documents = [
    {
      id: "DOC-2026-00124",
      requestId: "REQ-2026-00124",
      name: "Maria Santos",
      lrn: "987654321098",
      school: "Dasmariñas National High School",
      academicYear: "2025-2026",
      digitizedAt: "August 20, 2026",
      status: "Digitized",
    },
    {
      id: "DOC-2026-00123",
      requestId: "REQ-2026-00123",
      name: "Juan Dela Cruz",
      lrn: "123456789012",
      school: "Dasmariñas National High School",
      academicYear: "2025-2026",
      digitizedAt: "August 19, 2026",
      status: "Digitized",
    },
    {
      id: "DOC-2026-00122",
      requestId: "REQ-2026-00122",
      name: "Ana Santos",
      lrn: "456789012345",
      school: "Paliparan National High School",
      academicYear: "2024-2025",
      digitizedAt: "August 18, 2026",
      status: "Digitized",
    },
    {
      id: "DOC-2026-00121",
      requestId: "REQ-2026-00121",
      name: "Carlos Reyes",
      lrn: "789012345678",
      school: "Dasmariñas National High School",
      academicYear: "2025-2026",
      digitizedAt: "August 17, 2026",
      status: "Digitized",
    },
    {
      id: "DOC-2026-00120",
      requestId: "REQ-2026-00120",
      name: "Sofia Garcia",
      lrn: "345678901234",
      school: "Salawag National High School",
      academicYear: "2025-2026",
      digitizedAt: "August 16, 2026",
      status: "Digitized",
    },
    {
      id: "DOC-2026-00119",
      requestId: "REQ-2026-00119",
      name: "Miguel Bautista",
      lrn: "567890123456",
      school: "Paliparan National High School",
      academicYear: "2024-2025",
      digitizedAt: "August 15, 2026",
      status: "Digitized",
    },
  ];

  const totalDocuments = 128;
  const digitizedThisMonth = 24;
  const currentSchoolYear = 42;

  const filteredDocuments = useMemo(() => {
    const query = search.trim().toLowerCase();

    return documents.filter((document) => {
      const matchesSearch =
        !query ||
        document.name.toLowerCase().includes(query) ||
        document.lrn.toLowerCase().includes(query) ||
        document.school.toLowerCase().includes(query) ||
        document.requestId.toLowerCase().includes(query);

      const matchesYear =
        academicYear === "All" || document.academicYear === academicYear;

      return matchesSearch && matchesYear;
    });
  }, [search, academicYear]);

  const hasFilters = search || academicYear !== "All";

  const clearFilters = () => {
    setSearch("");
    setAcademicYear("All");
  };

  const getInitials = (name) =>
    name
      .split(" ")
      .map((word) => word[0])
      .join("")
      .slice(0, 2);

  const handleView = (documentId) => {
    setSelectedDocument(
      documents.find((document) => document.id === documentId),
    );
  };

  const handleDownload = (documentId) => {
    // UI-only
    console.log("Download Form 137:", documentId);
  };

  return (
    <div className="space-y-6">
      <Dialog
        open={!!selectedDocument}
        onOpenChange={(open) => {
          if (!open) setSelectedDocument(null);
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Form 137 record</DialogTitle>
            <DialogDescription>{selectedDocument?.id}</DialogDescription>
          </DialogHeader>
          {selectedDocument && (
            <dl className="grid grid-cols-2 gap-3 text-sm">
              <dt>Learner</dt>
              <dd>{selectedDocument.name}</dd>
              <dt>LRN</dt>
              <dd>{selectedDocument.lrn}</dd>
              <dt>School</dt>
              <dd>{selectedDocument.school}</dd>
              <dt>School year</dt>
              <dd>{selectedDocument.academicYear}</dd>
              <dt>Digitized</dt>
              <dd>{selectedDocument.digitizedAt}</dd>
            </dl>
          )}
        </DialogContent>
      </Dialog>
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-xl font-semibold tracking-tight">
              Digitized Form 137
            </h1>

            <Badge
              variant="secondary"
              className="bg-green-100 text-green-700 hover:bg-green-100"
            >
              Verified Records
            </Badge>
          </div>

          <p className="text-sm text-muted-foreground">
            Access and manage verified digitized Form 137 records.
          </p>
        </div>

        <Button variant="outline" onClick={() => navigate("/admin/requests")}>
          <FileText className="mr-2 size-4" />
          View Requests
        </Button>
      </div>

      {/* Statistics */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <Card>
          <CardContent className="flex items-center gap-4 p-5">
            <div className="flex size-11 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
              <FileText className="size-5" />
            </div>

            <div>
              <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                Total Form 137 Records
              </p>

              <p className="mt-1 text-2xl font-semibold tracking-tight text-center">
                {totalDocuments}
              </p>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="flex items-center gap-4 p-5">
            <div className="flex size-11 shrink-0 items-center justify-center rounded-lg bg-green-100 text-green-700">
              <FileCheck2 className="size-5" />
            </div>

            <div>
              <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                Digitized This Month
              </p>

              <p className="mt-1 text-2xl font-semibold tracking-tight text-center">
                {digitizedThisMonth}
              </p>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="flex items-center gap-4 p-5">
            <div className="flex size-11 shrink-0 items-center justify-center rounded-lg bg-blue-100 text-blue-700">
              <FileCheck2 className="size-5" />
            </div>

            <div>
              <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                School Year 2025-2026
              </p>

              <p className="mt-1 text-2xl font-semibold tracking-tight text-center">
                {currentSchoolYear}
              </p>

              <p className="mt-0.5 text-xs text-muted-foreground text-center">
                Digitized records
              </p>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Repository */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Form 137 Records</CardTitle>

          <CardDescription>
            Search and access verified learner permanent academic records.
          </CardDescription>
        </CardHeader>

        <CardContent className="space-y-5">
          {/* Search & Filters */}
          <div className="flex flex-col gap-3 sm:flex-row">
            <div className="relative flex-1">
              <Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />

              <Input
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="Search by student name, LRN, school, or request ID..."
                className="pl-9"
              />
            </div>

            <select
              value={academicYear}
              onChange={(event) => setAcademicYear(event.target.value)}
              className="h-10 rounded-md border bg-background px-3 text-sm outline-none focus:ring-2 focus:ring-ring"
            >
              <option value="All">All Academic Years</option>
              <option value="2025-2026">2025-2026</option>
              <option value="2024-2025">2024-2025</option>
            </select>
          </div>

          {/* Active Filters */}
          {hasFilters && (
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs text-muted-foreground">
                Active filters:
              </span>

              {search && <Badge variant="secondary">Search: {search}</Badge>}

              {academicYear !== "All" && (
                <Badge variant="secondary">{academicYear}</Badge>
              )}

              <Button
                variant="ghost"
                size="sm"
                className="h-7 px-2 text-muted-foreground"
                onClick={clearFilters}
              >
                <X className="mr-1 size-3" />
                Clear
              </Button>
            </div>
          )}

          <Separator />

          {/* Desktop Table */}
          <div className="hidden overflow-hidden rounded-lg border md:block">
            <div className="grid grid-cols-[2fr_1.7fr_1.3fr_1.2fr_1.3fr_auto] items-center gap-4 bg-muted/40 px-4 py-3 text-xs font-medium uppercase tracking-wider text-muted-foreground">
              <span>Learner</span>
              <span>School</span>
              <span>School Year</span>
              <span>Status</span>
              <span>Digitized</span>
              <span>Actions</span>
            </div>

            {filteredDocuments.length > 0 ? (
              filteredDocuments.map((document, index) => (
                <div
                  key={document.id}
                  className={`grid grid-cols-[2fr_1.7fr_1.3fr_1.2fr_1.3fr_auto] items-center gap-4 px-4 py-4 ${
                    index !== filteredDocuments.length - 1 ? "border-b" : ""
                  }`}
                >
                  {/* Learner */}
                  <div className="flex min-w-0 items-center gap-3">
                    <div className="flex size-9 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-bold text-primary">
                      {getInitials(document.name)}
                    </div>

                    <div className="min-w-0">
                      <p className="truncate text-sm font-semibold">
                        {document.name}
                      </p>

                      <p className="truncate text-xs text-muted-foreground">
                        LRN {document.lrn}
                      </p>
                    </div>
                  </div>

                  {/* School */}
                  <div className="min-w-0">
                    <p className="truncate text-sm font-medium">
                      {document.school}
                    </p>

                    <p className="truncate text-xs text-muted-foreground">
                      Form 137
                    </p>
                  </div>

                  {/* School Year */}
                  <p className="text-sm font-medium">{document.academicYear}</p>

                  {/* Status */}
                  <Badge
                    variant="secondary"
                    className="w-fit bg-green-100 text-green-700 hover:bg-green-100"
                  >
                    <FileCheck2 className="mr-1 size-3" />
                    Digitized
                  </Badge>

                  {/* Date */}
                  <p className="text-sm text-muted-foreground">
                    {document.digitizedAt}
                  </p>

                  {/* Actions */}
                  <div className="flex items-center gap-1">
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => handleView(document.id)}
                    >
                      View
                    </Button>

                    <Button
                      variant="ghost"
                      size="icon"
                      onClick={() => handleDownload(document.id)}
                      title="Download Form 137"
                    >
                      <Download className="size-4" />
                    </Button>
                  </div>
                </div>
              ))
            ) : (
              <EmptyState onClear={clearFilters} />
            )}
          </div>

          {/* Mobile Cards */}
          <div className="space-y-3 md:hidden">
            {filteredDocuments.length > 0 ? (
              filteredDocuments.map((document) => (
                <div key={document.id} className="rounded-lg border p-4">
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex min-w-0 items-center gap-3">
                      <div className="flex size-10 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-bold text-primary">
                        {getInitials(document.name)}
                      </div>

                      <div className="min-w-0">
                        <p className="truncate font-semibold">
                          {document.name}
                        </p>

                        <p className="text-xs text-muted-foreground">
                          LRN {document.lrn}
                        </p>
                      </div>
                    </div>

                    <Badge
                      variant="secondary"
                      className="shrink-0 bg-green-100 text-green-700 hover:bg-green-100"
                    >
                      Digitized
                    </Badge>
                  </div>

                  <Separator className="my-4" />

                  <div className="space-y-3">
                    <div>
                      <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                        Document
                      </p>

                      <p className="mt-1 text-sm font-medium">Form 137</p>
                    </div>

                    <div>
                      <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                        School
                      </p>

                      <p className="mt-1 text-sm font-medium">
                        {document.school}
                      </p>
                    </div>

                    <div className="grid grid-cols-2 gap-4">
                      <div>
                        <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                          School Year
                        </p>

                        <p className="mt-1 text-sm font-medium">
                          {document.academicYear}
                        </p>
                      </div>

                      <div>
                        <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                          Digitized
                        </p>

                        <p className="mt-1 text-sm text-muted-foreground">
                          {document.digitizedAt}
                        </p>
                      </div>
                    </div>

                    <div className="flex gap-2 pt-1">
                      <Button
                        className="flex-1"
                        onClick={() => handleView(document.id)}
                      >
                        View Form 137
                      </Button>

                      <Button
                        variant="outline"
                        size="icon"
                        onClick={() => handleDownload(document.id)}
                        title="Download Form 137"
                      >
                        <Download className="size-4" />
                      </Button>
                    </div>
                  </div>
                </div>
              ))
            ) : (
              <EmptyState onClear={clearFilters} />
            )}
          </div>

          {/* Pagination */}
          {filteredDocuments.length > 0 && (
            <>
              <Separator />

              <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                <p className="text-sm text-muted-foreground">
                  Showing{" "}
                  <span className="font-medium text-foreground">
                    1–{filteredDocuments.length}
                  </span>{" "}
                  of{" "}
                  <span className="font-medium text-foreground">
                    {totalDocuments}
                  </span>{" "}
                  Form 137 records
                </p>

                <div className="flex items-center gap-1">
                  <Button variant="outline" size="icon" disabled>
                    <ChevronLeft className="size-4" />
                  </Button>

                  <Button variant="default" size="sm" className="min-w-9">
                    1
                  </Button>

                  <Button variant="outline" size="sm">
                    2
                  </Button>

                  <Button variant="outline" size="sm">
                    3
                  </Button>

                  <span className="px-1 text-sm text-muted-foreground">
                    ...
                  </span>

                  <Button variant="outline" size="sm">
                    13
                  </Button>

                  <Button variant="outline" size="icon">
                    <ChevronRight className="size-4" />
                  </Button>
                </div>
              </div>
            </>
          )}
        </CardContent>
      </Card>
    </div>
  );
};

const EmptyState = ({ onClear }) => {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-16 text-center">
      <div className="flex size-14 items-center justify-center rounded-full bg-muted text-muted-foreground">
        <FileText className="size-6" />
      </div>

      <h3 className="mt-4 font-semibold">No Form 137 records found</h3>

      <p className="mt-1 max-w-sm text-sm text-muted-foreground">
        No digitized Form 137 records match your current search or filter.
      </p>

      <Button variant="outline" size="sm" className="mt-4" onClick={onClear}>
        Clear Filters
      </Button>
    </div>
  );
};

export default DocumentsPage;
