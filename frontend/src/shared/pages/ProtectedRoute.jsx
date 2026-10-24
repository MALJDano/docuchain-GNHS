import { useMe } from "@/features/account-management/hooks/useAuth";
import { Navigate, Outlet, useLocation } from "react-router";
import gulodLogo from "@/assets/images/gulodLogo.png";

export function ProtectedRoute() {
  const { data: user, isLoading: loading } = useMe();
  const location = useLocation();

  if (loading) {
    return (
      <div className="relative flex min-h-screen items-center justify-center overflow-hidden bg-background">
        {/* Background decoration */}
        <div className="absolute -left-32 -top-32 h-64 w-64 rounded-full bg-primary/5 blur-3xl" />
        <div className="absolute -bottom-32 -right-32 h-64 w-64 rounded-full bg-primary/5 blur-3xl" />

        <div className="relative flex flex-col items-center">
          {/* App icon */}
          <div className="mb-6 flex h-14 w-14 items-center justify-center rounded-2xl bg-primary text-primary-foreground shadow-lg shadow-primary/20">
            {/* <span className="text-xl font-bold">A</span> */}
            <img src={gulodLogo} alt="Gulod" className="size-10" />
          </div>

          {/* Spinner */}
          <div className="mb-5 h-7 w-7 animate-spin rounded-full border-[3px] border-muted border-t-primary" />

          <h2 className="text-sm font-semibold text-foreground">
            Checking your session
          </h2>

          <p className="mt-1 text-xs text-muted-foreground">
            Please wait while we securely sign you in.
          </p>
        </div>
      </div>
    );
  }

  if (!["Admin", "Teacher", "Registrar"].includes(user?.role)) {
    return <Navigate to="/admin/login" replace state={{ from: location }} />;
  }

  return <Outlet />;
}
