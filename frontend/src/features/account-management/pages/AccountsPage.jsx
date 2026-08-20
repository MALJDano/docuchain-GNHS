import { useMemo, useState } from "react";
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

const AccountsPage = () => {
  const [search, setSearch] = useState("");
  const [roleFilter, setRoleFilter] = useState("All");
  const [statusFilter, setStatusFilter] = useState("All");

  const [accounts, setAccounts] = useState([
    {
      id: 1,
      name: "Admin User",
      email: "admin@school.edu.ph",
      role: "Administrator",
      status: "Active",
      lastActive: "Today, 9:42 AM",
      initials: "AU",
    },
    {
      id: 2,
      name: "Maria Reyes",
      email: "maria.reyes@school.edu.ph",
      role: "Registrar",
      status: "Active",
      lastActive: "Today, 8:15 AM",
      initials: "MR",
    },
    {
      id: 3,
      name: "Juan Dela Cruz",
      email: "juan.delacruz@school.edu.ph",
      role: "Registrar",
      status: "Active",
      lastActive: "Yesterday, 4:30 PM",
      initials: "JD",
    },
    {
      id: 4,
      name: "Ana Santos",
      email: "ana.santos@school.edu.ph",
      role: "Staff",
      status: "Active",
      lastActive: "August 19, 2026",
      initials: "AS",
    },
    {
      id: 5,
      name: "Carlos Garcia",
      email: "carlos.garcia@school.edu.ph",
      role: "Staff",
      status: "Inactive",
      lastActive: "August 10, 2026",
      initials: "CG",
    },
  ]);

  const [isAddOpen, setIsAddOpen] = useState(false);
  const [editingAccount, setEditingAccount] = useState(null);
  const [deletingAccount, setDeletingAccount] = useState(null);

  const [formData, setFormData] = useState({
    name: "",
    email: "",
    role: "Staff",
    status: "Active",
  });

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

  const activeAccounts = accounts.filter(
    (account) => account.status === "Active",
  ).length;

  const administratorCount = accounts.filter(
    (account) => account.role === "Administrator",
  ).length;

  const staffCount = accounts.filter(
    (account) => account.role === "Staff",
  ).length;

  const hasFilters = search || roleFilter !== "All" || statusFilter !== "All";

  const clearFilters = () => {
    setSearch("");
    setRoleFilter("All");
    setStatusFilter("All");
  };

  const getInitials = (name) => {
    return name
      .split(" ")
      .map((word) => word[0])
      .join("")
      .slice(0, 2)
      .toUpperCase();
  };

  const openAddAccount = () => {
    setFormData({
      name: "",
      email: "",
      role: "Staff",
      status: "Active",
    });

    setIsAddOpen(true);
  };

  const openEditAccount = (account) => {
    setFormData({
      name: account.name,
      email: account.email,
      role: account.role,
      status: account.status,
    });

    setEditingAccount(account);
  };

  const closeModals = () => {
    setIsAddOpen(false);
    setEditingAccount(null);
    setDeletingAccount(null);
  };

  const handleFormChange = (field, value) => {
    setFormData((current) => ({
      ...current,
      [field]: value,
    }));
  };

  const handleAddAccount = () => {
    const newAccount = {
      id: Date.now(),
      name: formData.name || "New User",
      email: formData.email || "user@school.edu.ph",
      role: formData.role,
      status: formData.status,
      lastActive: "Never",
      initials: getInitials(formData.name || "New User"),
    };

    setAccounts((current) => [newAccount, ...current]);
    setIsAddOpen(false);
  };

  const handleSaveEdit = () => {
    setAccounts((current) =>
      current.map((account) =>
        account.id === editingAccount.id
          ? {
              ...account,
              name: formData.name,
              email: formData.email,
              role: formData.role,
              status: formData.status,
              initials: getInitials(formData.name),
            }
          : account,
      ),
    );

    setEditingAccount(null);
  };

  const handleDeleteAccount = () => {
    setAccounts((current) =>
      current.filter((account) => account.id !== deletingAccount.id),
    );

    setDeletingAccount(null);
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-xl font-semibold tracking-tight">
              Account Management
            </h1>

            <Badge
              variant="secondary"
              className="bg-blue-100 text-blue-700 hover:bg-blue-100"
            >
              {accounts.length} Accounts
            </Badge>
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

      {/* Statistics */}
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

              <p className="mt-1 text-2xl font-semibold tracking-tight">
                {accounts.length}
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

              <p className="mt-1 text-2xl font-semibold tracking-tight">
                {activeAccounts}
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

              <p className="mt-1 text-2xl font-semibold tracking-tight">
                {administratorCount}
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

              <p className="mt-1 text-2xl font-semibold tracking-tight">
                {staffCount}
              </p>
            </div>
          </CardContent>
        </Card>
      </div>

      {/* Accounts */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">System Accounts</CardTitle>

          <CardDescription>
            View, edit, and manage accounts with access to the system.
          </CardDescription>
        </CardHeader>

        <CardContent className="space-y-5">
          {/* Search & Filters */}
          <div className="flex flex-col gap-3 lg:flex-row">
            <div className="relative flex-1">
              <Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />

              <Input
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="Search by name or email..."
                className="pl-9"
              />
            </div>

            <select
              value={roleFilter}
              onChange={(event) => setRoleFilter(event.target.value)}
              className="h-10 rounded-md border bg-background px-3 text-sm outline-none focus:ring-2 focus:ring-ring"
            >
              <option value="All">All Roles</option>
              <option value="Administrator">Administrator</option>
              <option value="Registrar">Registrar</option>
              <option value="Staff">Staff</option>
            </select>

            <select
              value={statusFilter}
              onChange={(event) => setStatusFilter(event.target.value)}
              className="h-10 rounded-md border bg-background px-3 text-sm outline-none focus:ring-2 focus:ring-ring"
            >
              <option value="All">All Statuses</option>
              <option value="Active">Active</option>
              <option value="Inactive">Inactive</option>
            </select>
          </div>

          {/* Active Filters */}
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

          {/* Desktop Table */}
          <div className="hidden overflow-hidden rounded-lg border md:block">
            <div className="grid grid-cols-[2fr_2fr_1.2fr_1.1fr_1.5fr_auto] items-center gap-4 bg-muted/40 px-4 py-3 text-xs font-medium uppercase tracking-wider text-muted-foreground">
              <span>Account</span>
              <span>Email</span>
              <span>Role</span>
              <span>Status</span>
              <span>Last Active</span>
              <span>Actions</span>
            </div>

            {filteredAccounts.length > 0 ? (
              filteredAccounts.map((account, index) => (
                <div
                  key={account.id}
                  className={`grid grid-cols-[2fr_2fr_1.2fr_1.1fr_1.5fr_auto] items-center gap-4 px-4 py-4 ${
                    index !== filteredAccounts.length - 1 ? "border-b" : ""
                  }`}
                >
                  {/* Account */}
                  <div className="flex min-w-0 items-center gap-3">
                    <div className="flex size-9 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-bold text-primary">
                      {account.initials}
                    </div>

                    <div className="min-w-0">
                      <p className="truncate text-sm font-semibold">
                        {account.name}
                      </p>

                      <p className="truncate text-xs text-muted-foreground">
                        Account #{String(account.id).padStart(4, "0")}
                      </p>
                    </div>
                  </div>

                  {/* Email */}
                  <div className="flex min-w-0 items-center gap-2">
                    <Mail className="size-3.5 shrink-0 text-muted-foreground" />

                    <p className="truncate text-sm">{account.email}</p>
                  </div>

                  {/* Role */}
                  <Badge variant="outline" className="w-fit font-medium">
                    {account.role}
                  </Badge>

                  {/* Status */}
                  <Badge
                    variant="secondary"
                    className={
                      account.status === "Active"
                        ? "w-fit bg-green-100 text-green-700 hover:bg-green-100"
                        : "w-fit bg-muted text-muted-foreground hover:bg-muted"
                    }
                  >
                    {account.status}
                  </Badge>

                  {/* Last Active */}
                  <p className="text-sm text-muted-foreground">
                    {account.lastActive}
                  </p>

                  {/* Actions */}
                  <div className="flex items-center justify-end gap-1">
                    <Button
                      variant="ghost"
                      size="icon"
                      onClick={() => openEditAccount(account)}
                      title="Edit account"
                    >
                      <Edit3 className="size-4" />
                    </Button>

                    <Button
                      variant="ghost"
                      size="icon"
                      onClick={() => setDeletingAccount(account)}
                      className="text-destructive hover:bg-destructive/5 hover:text-destructive"
                      title="Delete account"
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

          {/* Mobile Cards */}
          <div className="space-y-3 md:hidden">
            {filteredAccounts.length > 0 ? (
              filteredAccounts.map((account) => (
                <div key={account.id} className="rounded-lg border p-4">
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex min-w-0 items-center gap-3">
                      <div className="flex size-10 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-bold text-primary">
                        {account.initials}
                      </div>

                      <div className="min-w-0">
                        <p className="truncate font-semibold">{account.name}</p>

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

                      <p className="mt-1 text-sm font-medium">{account.role}</p>
                    </div>

                    <div>
                      <p className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                        Last Active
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
                      onClick={() => openEditAccount(account)}
                    >
                      <Edit3 className="mr-2 size-4" />
                      Edit
                    </Button>

                    <Button
                      variant="outline"
                      size="icon"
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

          {/* Pagination */}
          {filteredAccounts.length > 0 && (
            <>
              <Separator />

              <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                <p className="text-sm text-muted-foreground">
                  Showing{" "}
                  <span className="font-medium text-foreground">
                    1–{filteredAccounts.length}
                  </span>{" "}
                  of{" "}
                  <span className="font-medium text-foreground">
                    {accounts.length}
                  </span>{" "}
                  accounts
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
                    5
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

      {/* Add Account */}
      <AccountModal
        open={isAddOpen}
        title="Add Account"
        description="Create a new account with access to the document management system."
        formData={formData}
        onChange={handleFormChange}
        onClose={closeModals}
        onSubmit={handleAddAccount}
        submitLabel="Create Account"
      />

      {/* Edit Account */}
      <AccountModal
        open={!!editingAccount}
        title="Edit Account"
        description={
          editingAccount
            ? `Update the account information for ${editingAccount.name}.`
            : ""
        }
        formData={formData}
        onChange={handleFormChange}
        onClose={closeModals}
        onSubmit={handleSaveEdit}
        submitLabel="Save Changes"
      />

      {/* Delete Account */}
      <DeleteModal
        open={!!deletingAccount}
        account={deletingAccount}
        onClose={closeModals}
        onDelete={handleDeleteAccount}
      />
    </div>
  );
};

/* =======================================================
   Account Modal
======================================================= */

const AccountModal = ({
  open,
  title,
  description,
  formData,
  onChange,
  onClose,
  onSubmit,
  submitLabel,
}) => {
  return (
    <Dialog
      open={open}
      onOpenChange={(value) => {
        if (!value) onClose();
      }}
    >
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>

          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>

        <div className="space-y-5 py-2">
          {/* Name */}
          <div className="space-y-2">
            <label htmlFor="account-name" className="text-sm font-medium">
              Full Name
            </label>

            <Input
              id="account-name"
              value={formData.name}
              onChange={(event) => onChange("name", event.target.value)}
              placeholder="Enter full name"
            />
          </div>

          {/* Email */}
          <div className="space-y-2">
            <label htmlFor="account-email" className="text-sm font-medium">
              Email Address
            </label>

            <Input
              id="account-email"
              type="email"
              value={formData.email}
              onChange={(event) => onChange("email", event.target.value)}
              placeholder="name@school.edu.ph"
            />
          </div>

          {/* Role */}
          <div className="space-y-2">
            <label htmlFor="account-role" className="text-sm font-medium">
              Role
            </label>

            <select
              id="account-role"
              value={formData.role}
              onChange={(event) => onChange("role", event.target.value)}
              className="h-10 w-full rounded-md border bg-background px-3 text-sm outline-none focus:ring-2 focus:ring-ring"
            >
              <option value="Administrator">Administrator</option>
              <option value="Registrar">Registrar</option>
              <option value="Staff">Staff</option>
            </select>
          </div>

          {/* Status */}
          <div className="space-y-2">
            <label htmlFor="account-status" className="text-sm font-medium">
              Account Status
            </label>

            <select
              id="account-status"
              value={formData.status}
              onChange={(event) => onChange("status", event.target.value)}
              className="h-10 w-full rounded-md border bg-background px-3 text-sm outline-none focus:ring-2 focus:ring-ring"
            >
              <option value="Active">Active</option>
              <option value="Inactive">Inactive</option>
            </select>
          </div>
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>

          <Button onClick={onSubmit}>
            <Check className="mr-2 size-4" />
            {submitLabel}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
};

/* =======================================================
   Delete Confirmation Modal
======================================================= */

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

/* =======================================================
   Empty State
======================================================= */

const EmptyState = ({ onClear }) => {
  return (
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
};

export default AccountsPage;
