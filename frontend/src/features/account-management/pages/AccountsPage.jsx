import { useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import {
  Check,
  ChevronLeft,
  ChevronRight,
  Edit3,
  Mail,
  Plus,
  Search,
  ShieldCheck,
  Trash2,
  UserRound,
  Users,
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
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/shared/components/ui/dialog";

import {
  useAccounts,
  useCreateAccount,
} from "@/features/account-management/hooks/useAccounts";
import { toast } from "sonner";

const ITEMS_PER_PAGE = 10;

const getInitials = (email = "") => {
  const username = email.split("@")[0] || "";
  const parts = username.split(/[._\-\s]+/).filter(Boolean);

  if (parts.length >= 2) {
    return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  }

  return username.slice(0, 2).toUpperCase() || "US";
};

const formatDate = (date) => {
  if (!date) return "Never";

  const parsedDate = new Date(date);

  if (Number.isNaN(parsedDate.getTime())) {
    return "Never";
  }

  return parsedDate.toLocaleDateString("en-US", {
    year: "numeric",
    month: "long",
    day: "numeric",
  });
};

const formatRole = (role) => {
  if (!role) return "Staff";

  if (role.toLowerCase() === "admin") {
    return "Administrator";
  }

  return role.charAt(0).toUpperCase() + role.slice(1).toLowerCase();
};

const normalizeAccount = (account, index) => ({
  ...account,
  id: account.id ?? account.email ?? index,
  name:
    account.name || account.full_name || account.email?.split("@")[0] || "User",
  email: account.email || "",
  role: formatRole(account.role),
  status: account.is_active ? "Active" : "Inactive",
  lastActive: account.updated_at ? formatDate(account.updated_at) : "Never",
  initials: getInitials(account.email),
});

const defaultFormValues = {
  email: "",
  password: "",
  confirm_password: "",
  role: "Teacher",
};

const AccountsPage = () => {
  const {
    data: accountsData = [],
    isLoading,
    isError,
    error,
    refetch,
  } = useAccounts();

  const createAccount = useCreateAccount();

  const accounts = useMemo(
    () =>
      Array.isArray(accountsData) ? accountsData.map(normalizeAccount) : [],
    [accountsData],
  );

  const [search, setSearch] = useState("");
  const [roleFilter, setRoleFilter] = useState("All");
  const [statusFilter, setStatusFilter] = useState("All");
  const [currentPage, setCurrentPage] = useState(1);
  const [isAddOpen, setIsAddOpen] = useState(false);
  const [deletingAccount, setDeletingAccount] = useState(null);

  const filteredAccounts = useMemo(() => {
    const query = search.trim().toLowerCase();

    return accounts.filter((account) => {
      const matchesSearch =
        !query ||
        account.name.toLowerCase().includes(query) ||
        account.email.toLowerCase().includes(query);

      const matchesRole = roleFilter === "All" || account.role === roleFilter;

      const matchesStatus =
        statusFilter === "All" || account.status === statusFilter;

      return matchesSearch && matchesRole && matchesStatus;
    });
  }, [accounts, search, roleFilter, statusFilter]);

  const totalPages = Math.max(
    1,
    Math.ceil(filteredAccounts.length / ITEMS_PER_PAGE),
  );

  const page = Math.min(currentPage, totalPages);

  const paginatedAccounts = useMemo(() => {
    const start = (page - 1) * ITEMS_PER_PAGE;
    return filteredAccounts.slice(start, start + ITEMS_PER_PAGE);
  }, [filteredAccounts, page]);

  const startItem =
    filteredAccounts.length === 0 ? 0 : (page - 1) * ITEMS_PER_PAGE + 1;

  const endItem = Math.min(page * ITEMS_PER_PAGE, filteredAccounts.length);

  const activeAccounts = accounts.filter(
    (account) => account.status === "Active",
  ).length;

  const administratorCount = accounts.filter(
    (account) => account.role === "Administrator",
  ).length;

  const staffCount = accounts.filter(
    (account) => account.role === "Teacher" || account.role === "Registrar",
  ).length;

  const hasFilters = search || roleFilter !== "All" || statusFilter !== "All";

  const clearFilters = () => {
    setSearch("");
    setRoleFilter("All");
    setStatusFilter("All");
    setCurrentPage(1);
  };

  const openAddAccount = () => {
    createAccount.reset();
    setIsAddOpen(true);
  };

  const closeModals = () => {
    if (createAccount.isPending) return;

    setIsAddOpen(false);
    setDeletingAccount(null);
  };

  const handleAddAccount = async (data) => {
    await createAccount.mutateAsync({
      email: data.email.trim(),
      password: data.password,
      confirm_password: data.confirm_password,
      role: data.role,
    });

    setIsAddOpen(false);
    toast.success("Account Created Successfully");
  };

  const handleDeleteAccount = () => {
    setDeletingAccount(null);
  };

  const goToPage = (nextPage) => {
    setCurrentPage(Math.max(1, Math.min(nextPage, totalPages)));
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-xl font-semibold tracking-tight">
              Account Management
            </h1>

            {!isLoading && (
              <Badge
                variant="secondary"
                className="bg-blue-100 text-blue-700 hover:bg-blue-100"
              >
                {accounts.length} Accounts
              </Badge>
            )}
          </div>

          <p className="text-sm text-muted-foreground">
            Manage staff accounts and control access to the document management
            system.
          </p>
        </div>

        <Button onClick={openAddAccount}>
          <Plus className="mr-2 size-4" />
          Add Account
        </Button>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card>
          <CardContent className="flex items-center gap-4 p-5">
            <div className="flex size-11 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
              <Users className="size-5" />
            </div>

            <div>
              <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                Total Accounts
              </p>

              <p className="mt-1 text-2xl font-semibold tracking-tight text-center">
                {isLoading ? "—" : accounts.length}
              </p>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="flex items-center gap-4 p-5">
            <div className="flex size-11 shrink-0 items-center justify-center rounded-lg bg-green-100 text-green-700">
              <Check className="size-5" />
            </div>

            <div>
              <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                Active Accounts
              </p>

              <p className="mt-1 text-2xl font-semibold tracking-tight text-center">
                {isLoading ? "—" : activeAccounts}
              </p>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="flex items-center gap-4 p-5">
            <div className="flex size-11 shrink-0 items-center justify-center rounded-lg bg-purple-100 text-purple-700">
              <ShieldCheck className="size-5" />
            </div>

            <div>
              <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                Administrators
              </p>

              <p className="mt-1 text-2xl font-semibold tracking-tight text-center">
                {isLoading ? "—" : administratorCount}
              </p>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="flex items-center gap-4 p-5">
            <div className="flex size-11 shrink-0 items-center justify-center rounded-lg bg-muted text-muted-foreground">
              <UserRound className="size-5" />
            </div>

            <div>
              <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                Staff Accounts
              </p>

              <p className="mt-1 text-2xl font-semibold tracking-tight text-center">
                {isLoading ? "—" : staffCount}
              </p>
            </div>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">System Accounts</CardTitle>

          <CardDescription>
            View, edit, and manage accounts with access to the system.
          </CardDescription>
        </CardHeader>

        <CardContent className="space-y-5">
          <div className="flex flex-col gap-3 lg:flex-row">
            <div className="relative flex-1">
              <Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />

              <Input
                value={search}
                onChange={(event) => {
                  setSearch(event.target.value);
                  setCurrentPage(1);
                }}
                placeholder="Search by name or email..."
                className="pl-9"
              />
            </div>

            <select
              value={roleFilter}
              onChange={(event) => {
                setRoleFilter(event.target.value);
                setCurrentPage(1);
              }}
              className="h-10 rounded-md border bg-background px-3 text-sm outline-none focus:ring-2 focus:ring-ring"
            >
              <option value="All">All Roles</option>
              <option value="Administrator">Administrator</option>
              <option value="Registrar">Registrar</option>
              <option value="Teacher">Teacher</option>
            </select>

            <select
              value={statusFilter}
              onChange={(event) => {
                setStatusFilter(event.target.value);
                setCurrentPage(1);
              }}
              className="h-10 rounded-md border bg-background px-3 text-sm outline-none focus:ring-2 focus:ring-ring"
            >
              <option value="All">All Statuses</option>
              <option value="Active">Active</option>
              <option value="Inactive">Inactive</option>
            </select>
          </div>

          {hasFilters && (
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs text-muted-foreground">
                Active filters:
              </span>

              {search && <Badge variant="secondary">Search: {search}</Badge>}

              {roleFilter !== "All" && (
                <Badge variant="secondary">{roleFilter}</Badge>
              )}

              {statusFilter !== "All" && (
                <Badge variant="secondary">{statusFilter}</Badge>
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

          {isLoading && (
            <div className="flex items-center justify-center rounded-lg border py-16">
              <div className="text-center">
                <div className="mx-auto size-6 animate-spin rounded-full border-2 border-muted border-t-primary" />

                <p className="mt-3 text-sm text-muted-foreground">
                  Loading accounts...
                </p>
              </div>
            </div>
          )}

          {isError && !isLoading && (
            <div className="flex flex-col items-center justify-center rounded-lg border px-6 py-16 text-center">
              <div className="flex size-14 items-center justify-center rounded-full bg-destructive/10 text-destructive">
                <X className="size-6" />
              </div>

              <h3 className="mt-4 font-semibold">Failed to load accounts</h3>

              <p className="mt-1 max-w-sm text-sm text-muted-foreground">
                {error?.response?.data?.message ||
                  error?.message ||
                  "Something went wrong while loading the accounts."}
              </p>

              <Button
                variant="outline"
                size="sm"
                className="mt-4"
                onClick={() => refetch()}
              >
                Try Again
              </Button>
            </div>
          )}

          {!isLoading && !isError && (
            <>
              <div className="hidden overflow-hidden rounded-lg border md:block">
                <div className="grid grid-cols-[2fr_2fr_1.2fr_1.1fr_1.5fr_auto] items-center gap-4 bg-muted/40 px-4 py-3 text-xs font-medium uppercase tracking-wider text-muted-foreground">
                  <span>Account</span>
                  <span>Email</span>
                  <span>Role</span>
                  <span>Status</span>
                  <span>Last Updated</span>
                  <span>Actions</span>
                </div>

                {paginatedAccounts.length > 0 ? (
                  paginatedAccounts.map((account, index) => (
                    <div
                      key={account.id}
                      className={`grid grid-cols-[2fr_2fr_1.2fr_1.1fr_1.5fr_auto] items-center gap-4 px-4 py-4 ${
                        index !== paginatedAccounts.length - 1 ? "border-b" : ""
                      }`}
                    >
                      <div className="flex min-w-0 items-center gap-3">
                        <div className="flex size-9 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-bold text-primary">
                          {account.initials}
                        </div>

                        <div className="min-w-0">
                          <p className="truncate text-sm font-semibold">
                            {account.name}
                          </p>

                          <p className="truncate text-xs text-muted-foreground">
                            Account #
                            {String(
                              (page - 1) * ITEMS_PER_PAGE + index + 1,
                            ).padStart(4, "0")}
                          </p>
                        </div>
                      </div>

                      <div className="flex min-w-0 items-center gap-2">
                        <Mail className="size-3.5 shrink-0 text-muted-foreground" />

                        <p className="truncate text-sm">{account.email}</p>
                      </div>

                      <Badge variant="outline" className="w-fit font-medium">
                        {account.role}
                      </Badge>

                      <Badge
                        variant="secondary"
                        className={
                          account.status === "Active"
                            ? "w-fit bg-green-100 text-green-700 hover:bg-green-100"
                            : "w-fit"
                        }
                      >
                        {account.status}
                      </Badge>

                      <p className="text-sm text-muted-foreground">
                        {account.lastActive}
                      </p>

                      <div className="flex items-center justify-end gap-1">
                        <Button
                          variant="ghost"
                          size="icon"
                          title="Edit account"
                          onClick={() => {}}
                          disabled
                        >
                          <Edit3 className="size-4" />
                        </Button>

                        <Button
                          variant="ghost"
                          size="icon"
                          title="Delete account"
                          disabled
                          onClick={() => setDeletingAccount(account)}
                          className="text-destructive hover:bg-destructive/5 hover:text-destructive"
                        >
                          <Trash2 className="size-4" />
                        </Button>
                      </div>
                    </div>
                  ))
                ) : (
                  <EmptyState onClear={clearFilters} />
                )}
              </div>

              <div className="space-y-3 md:hidden">
                {paginatedAccounts.length > 0 ? (
                  paginatedAccounts.map((account) => (
                    <div key={account.id} className="rounded-lg border p-4">
                      <div className="flex items-start justify-between gap-3">
                        <div className="flex min-w-0 items-center gap-3">
                          <div className="flex size-10 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-bold text-primary">
                            {account.initials}
                          </div>

                          <div className="min-w-0">
                            <p className="truncate font-semibold">
                              {account.name}
                            </p>

                            <p className="truncate text-xs text-muted-foreground">
                              {account.email}
                            </p>
                          </div>
                        </div>

                        <Badge
                          variant="secondary"
                          className={
                            account.status === "Active"
                              ? "shrink-0 bg-green-100 text-green-700 hover:bg-green-100"
                              : "shrink-0"
                          }
                        >
                          {account.status}
                        </Badge>
                      </div>

                      <Separator className="my-4" />

                      <div className="grid grid-cols-2 gap-4">
                        <div>
                          <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                            Role
                          </p>

                          <p className="mt-1 text-sm font-medium">
                            {account.role}
                          </p>
                        </div>

                        <div>
                          <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                            Last Updated
                          </p>

                          <p className="mt-1 text-sm text-muted-foreground">
                            {account.lastActive}
                          </p>
                        </div>
                      </div>

                      <div className="mt-4 flex gap-2">
                        <Button
                          variant="outline"
                          className="flex-1"
                          onClick={() => {}}
                        >
                          <Edit3 className="mr-2 size-4" />
                          Edit
                        </Button>

                        <Button
                          variant="outline"
                          size="icon"
                          onClick={() => setDeletingAccount(account)}
                          className="text-destructive hover:bg-destructive/5 hover:text-destructive"
                          disabled
                        >
                          <Trash2 className="size-4" />
                        </Button>
                      </div>
                    </div>
                  ))
                ) : (
                  <EmptyState onClear={clearFilters} />
                )}
              </div>

              {filteredAccounts.length > 0 && (
                <>
                  <Separator />

                  <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                    <p className="text-sm text-muted-foreground">
                      Showing{" "}
                      <span className="font-medium text-foreground">
                        {startItem}–{endItem}
                      </span>{" "}
                      of{" "}
                      <span className="font-medium text-foreground">
                        {filteredAccounts.length}
                      </span>{" "}
                      accounts
                    </p>

                    {totalPages > 1 && (
                      <div className="flex items-center gap-1">
                        <Button
                          variant="outline"
                          size="icon"
                          disabled={page === 1}
                          onClick={() => goToPage(page - 1)}
                        >
                          <ChevronLeft className="size-4" />
                        </Button>

                        {Array.from(
                          { length: totalPages },
                          (_, index) => index + 1,
                        ).map((pageNumber) => (
                          <Button
                            key={pageNumber}
                            variant={
                              page === pageNumber ? "default" : "outline"
                            }
                            size="sm"
                            className="min-w-9"
                            onClick={() => goToPage(pageNumber)}
                          >
                            {pageNumber}
                          </Button>
                        ))}

                        <Button
                          variant="outline"
                          size="icon"
                          disabled={page === totalPages}
                          onClick={() => goToPage(page + 1)}
                        >
                          <ChevronRight className="size-4" />
                        </Button>
                      </div>
                    )}
                  </div>
                </>
              )}
            </>
          )}
        </CardContent>
      </Card>

      <AccountModal
        open={isAddOpen}
        onClose={closeModals}
        onSubmit={handleAddAccount}
        isSubmitting={createAccount.isPending}
        error={createAccount.error}
      />

      <DeleteModal
        open={!!deletingAccount}
        account={deletingAccount}
        onClose={closeModals}
        onDelete={handleDeleteAccount}
      />
    </div>
  );
};

const AccountModal = ({ open, onClose, onSubmit, isSubmitting, error }) => {
  const {
    register,
    handleSubmit,
    watch,
    reset,
    formState: { errors },
  } = useForm({
    defaultValues: defaultFormValues,
  });

  const password = watch("password");

  const handleClose = () => {
    if (isSubmitting) return;

    reset(defaultFormValues);
    onClose();
  };

  const submit = async (data) => {
    try {
      await onSubmit(data);
      reset(defaultFormValues);
    } catch {
      return;
    }
  };

  const apiError =
    error?.response?.data?.message ||
    error?.response?.data?.detail ||
    error?.message ||
    "";

  return (
    <Dialog
      open={open}
      onOpenChange={(value) => {
        if (!value) handleClose();
      }}
    >
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Add Account</DialogTitle>

          <DialogDescription>
            Create a new account with access to the document management system.
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={handleSubmit(submit)}>
          <div className="space-y-5 py-2">
            {apiError && (
              <div className="rounded-md border border-destructive/30 bg-destructive/10 px-4 py-3 text-sm text-destructive">
                {apiError}
              </div>
            )}

            <div className="space-y-2">
              <label htmlFor="account-email" className="text-sm font-medium">
                Email Address
              </label>

              <Input
                id="account-email"
                type="email"
                placeholder="name@school.edu.ph"
                disabled={isSubmitting}
                aria-invalid={!!errors.email}
                {...register("email", {
                  required: "Email address is required.",
                  pattern: {
                    value: /^[^\s@]+@[^\s@]+\.[^\s@]+$/,
                    message: "Please enter a valid email address.",
                  },
                })}
              />

              {errors.email && (
                <p className="text-sm text-destructive">
                  {errors.email.message}
                </p>
              )}
            </div>

            <div className="space-y-2">
              <label htmlFor="account-password" className="text-sm font-medium">
                Password
              </label>

              <Input
                id="account-password"
                type="password"
                placeholder="Enter password"
                disabled={isSubmitting}
                aria-invalid={!!errors.password}
                {...register("password", {
                  required: "Password is required.",
                  minLength: {
                    value: 8,
                    message: "Password must be at least 8 characters.",
                  },
                })}
              />

              {errors.password && (
                <p className="text-sm text-destructive">
                  {errors.password.message}
                </p>
              )}
            </div>

            <div className="space-y-2">
              <label
                htmlFor="account-confirm-password"
                className="text-sm font-medium"
              >
                Confirm Password
              </label>

              <Input
                id="account-confirm-password"
                type="password"
                placeholder="Confirm password"
                disabled={isSubmitting}
                aria-invalid={!!errors.confirm_password}
                {...register("confirm_password", {
                  required: "Please confirm the password.",
                  validate: (value) =>
                    value === password || "Passwords do not match.",
                })}
              />

              {errors.confirm_password && (
                <p className="text-sm text-destructive">
                  {errors.confirm_password.message}
                </p>
              )}
            </div>

            <div className="space-y-2">
              <label htmlFor="account-role" className="text-sm font-medium">
                Role
              </label>

              <select
                id="account-role"
                disabled={isSubmitting}
                className="h-10 w-full rounded-md border bg-background px-3 text-sm outline-none focus:ring-2 focus:ring-ring"
                {...register("role", {
                  required: "Role is required.",
                })}
              >
                <option value="Admin">Administrator</option>
                <option value="Teacher">Teacher</option>
                <option value="Registrar">Registrar</option>
              </select>

              {errors.role && (
                <p className="text-sm text-destructive">
                  {errors.role.message}
                </p>
              )}
            </div>
          </div>

          <DialogFooter className="mt-5">
            <Button
              type="button"
              variant="outline"
              onClick={handleClose}
              disabled={isSubmitting}
            >
              Cancel
            </Button>

            <Button type="submit" disabled={isSubmitting}>
              {isSubmitting ? (
                <>
                  <span className="mr-2 size-4 animate-spin rounded-full border-2 border-primary-foreground/30 border-t-primary-foreground" />
                  Creating...
                </>
              ) : (
                <>
                  <Check className="mr-2 size-4" />
                  Create Account
                </>
              )}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
};

const DeleteModal = ({ open, account, onClose, onDelete }) => {
  if (!account) return null;

  return (
    <Dialog
      open={open}
      onOpenChange={(value) => {
        if (!value) onClose();
      }}
    >
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <div className="flex size-12 items-center justify-center rounded-full bg-red-100 text-red-700">
            <Trash2 className="size-5" />
          </div>

          <DialogTitle className="pt-2">Delete Account?</DialogTitle>

          <DialogDescription className="leading-6">
            Are you sure you want to delete{" "}
            <span className="font-semibold text-foreground">
              {account.name}
            </span>
            ? This action will remove the account from the system.
          </DialogDescription>
        </DialogHeader>

        <div className="rounded-lg bg-muted/50 p-4">
          <div className="flex items-center gap-3">
            <div className="flex size-10 items-center justify-center rounded-full bg-primary/10 text-xs font-bold text-primary">
              {account.initials}
            </div>

            <div>
              <p className="text-sm font-semibold">{account.name}</p>

              <p className="text-xs text-muted-foreground">{account.email}</p>
            </div>
          </div>
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>

          <Button variant="destructive" onClick={onDelete}>
            <Trash2 className="mr-2 size-4" />
            Delete Account
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};

const EmptyState = ({ onClear }) => (
  <div className="flex flex-col items-center justify-center px-6 py-16 text-center">
    <div className="flex size-14 items-center justify-center rounded-full bg-muted text-muted-foreground">
      <Users className="size-6" />
    </div>

    <h3 className="mt-4 font-semibold">No accounts found</h3>

    <p className="mt-1 max-w-sm text-sm text-muted-foreground">
      No accounts match your current search or filters.
    </p>

    <Button variant="outline" size="sm" className="mt-4" onClick={onClear}>
      Clear Filters
    </Button>
  </div>
);

export default AccountsPage;
