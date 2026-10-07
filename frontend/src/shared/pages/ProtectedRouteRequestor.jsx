import { useMe } from "@/features/account-management/hooks/useAuth";
import { Navigate, Outlet, useLocation } from "react-router";
import gulodLogo from "@/assets/images/gulodLogo.png";

export function ProtectedRouteRequestor() {
  const { data: user, isLoading: loading } = useMe();
  const location = useLocation();

  if (loading) {
    return (
      <div className="relative flex min-h-screen items-center justify-center overflow-hidden bg-white">
        {/* Background decoration */}
        <div className="absolute -left-32 -top-32 h-72 w-72 rounded-full bg-green-500/5 blur-3xl" />
        <div className="absolute -bottom-32 -right-32 h-72 w-72 rounded-full bg-green-500/5 blur-3xl" />

        <div className="relative flex flex-col items-center">
          {/* Logo */}
          <div className="mb-6 flex size-16 items-center justify-center rounded-2xl bg-green-50 p-3 shadow-sm">
            <img
              src={gulodLogo}
              alt="Gulod National Highschool"
              className="size-full object-contain"
            />
          </div>

          {/* Spinner */}
          <div className="mb-5 size-7 animate-spin rounded-full border-[3px] border-green-100 border-t-green-700" />

          <h2 className="text-sm font-semibold text-gray-900">
            Checking your session
          </h2>

          <p className="mt-1 text-xs text-gray-500">
            Please wait while we verify your account.
          </p>
        </div>
      </div>
    );
  }

  if (user?.role !== "Requestor") {
    return (
      <Navigate to="/requestor/login" replace state={{ from: location }} />
    );
  }

  return <Outlet />;
}
