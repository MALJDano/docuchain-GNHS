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
import Dashboard from "./features/dashboard/pages/DashboardPage";
import Requests from "./features/request-management/pages/RequestsPage";
import RequestDetails from "./features/request-management/pages/RequestDetails";
import UploadPage from "./features/document-digitization/pages/UploadPage";
import ReviewPage from "./features/document-digitization/pages/ReviewPage";
import DocumentsPage from "./features/document-viewer/pages/DocumentsPage";
import AccountsPage from "./features/account-management/pages/AccountsPage";
import ModelLabPage from "./features/model-lab/pages/ModelLabPage";
import { ProtectedRoute } from "./shared/pages/ProtectedRoute";
import { ProtectedRouteRequestor } from "./shared/pages/ProtectedRouteRequestor";
import LandingPage from "./features/landing/pages/LandingPage";
import LandingEditorPage from "./features/landing/pages/LandingEditorPage";

function App() {
  return (
    <ErrorBoundary>
      <QueryClientProvider client={queryClient}>
        <Routes>
          {/* Login */}
          <Route path="/" element={<LandingPage />} />
          <Route path="/admin/login" element={<LoginPage />} />
          <Route path="/requestor/login" element={<RequestorLogin />} />

          {/* Admin */}
          <Route element={<ProtectedRoute />}>
            <Route path="/admin" element={<MasterLayout />}>
              <Route index element={<Navigate to="home" replace />} />
              <Route path="home" element={<Dashboard />} />
              <Route path="landing-page" element={<LandingEditorPage />} />
              <Route path="accounts" element={<AccountsPage />} />
              <Route path="requests">
                <Route index element={<Requests />} />
                <Route path=":id" element={<RequestDetails />} />
                <Route path=":id/upload" element={<UploadPage />} />
                <Route path=":id/review" element={<ReviewPage />} />
              </Route>
              <Route path="documents" element={<DocumentsPage />} />
              <Route path="model-lab" element={<ModelLabPage />} />
              <Route path="profile" element={<>Profile Page</>} />
            </Route>
          </Route>

          {/* Requestor */}
          <Route element={<ProtectedRouteRequestor />}>
            <Route path="/requestor" element={<RequestorLayout />}>
              <Route index element={<Navigate to="dashboard" replace />} />
              <Route path="dashboard" element={<RequestorDashboard />} />
              <Route path="requests">
                <Route index element={<RequestsPage />} />
                <Route path=":requestId" element={<RequestDetailsPage />} />
              </Route>
              <Route path="new-request" element={<NewRequestPage />} />
              <Route path="documents" element={<>Approved Documents Page</>} />
            </Route>
          </Route>

          {/* Not Found Page */}
          <Route path="*" element={<NotFoundPage />} />
        </Routes>
      </QueryClientProvider>
    </ErrorBoundary>
  );
}

export default App;
// commit
