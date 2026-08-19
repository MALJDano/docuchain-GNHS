import { Navigate, Route, Routes } from "react-router";
import LoginPage from "./features/account-management/pages/LoginPage";
import { QueryClientProvider } from "@tanstack/react-query";
import { queryClient } from "./shared/lib/tanstack-query/tanstack-query.client";
import NotFoundPage from "./shared/pages/NotFoundPage";
import MasterLayout from "./shared/layouts/MasterLayout";
import RequestorLayout from "./shared/layouts/RequestorLayout";
import RequestorDashboard from "./features/requestor/pages/DashboardPage";
import NewRequestPage from "./features/requestor/pages/NewRequestPage";
import RequestorLogin from "./features/requestor/pages/RequestorLoginPage";
import ErrorBoundary from "./shared/components/custom/ErrorBoundary";
import RequestsPage from "./features/requestor/pages/RequestsPage";
import RequestDetailsPage from "./features/requestor/pages/RequestDetailsPage";

function App() {
  return (
    <ErrorBoundary>
      <QueryClientProvider client={queryClient}>
        <Routes>
          {/* Login */}
          <Route path="/" element={<Navigate to="/login" replace />} />
          <Route path="/login" element={<LoginPage />} />
          <Route path="/requestor/login" element={<RequestorLogin />} />

          {/* Admin */}
          <Route element={<MasterLayout />}>
            <Route path="/home" element={<>asdqwewq</>} />
          </Route>

          {/* Requestor */}
          <Route path="/requestor" element={<RequestorLayout />}>
            <Route index element={<Navigate to="dashboard" replace />} />
            <Route path="dashboard" element={<RequestorDashboard />} />
            <Route path="requests">
              <Route index element={<RequestsPage />} />
              <Route path=":requestId" element={<RequestDetailsPage />} />
            </Route>
            <Route path="new-request" element={<NewRequestPage />} />
          </Route>

          {/* Not Found Page */}
          <Route path="*" element={<NotFoundPage />} />
        </Routes>
      </QueryClientProvider>
    </ErrorBoundary>
  );
}

export default App;

// test commit 1
// test commit 2
// test commit 3
