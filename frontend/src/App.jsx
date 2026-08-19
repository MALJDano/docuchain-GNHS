import { Navigate, Route, Routes } from "react-router";
import LoginPage from "./features/account-management/pages/LoginPage";
import { QueryClientProvider } from "@tanstack/react-query";
import { queryClient } from "./shared/lib/tanstack-query/tanstack-query.client";
import NotFoundPage from "./shared/pages/NotFoundPage";
import MasterLayout from "./shared/layouts/MasterLayout";

function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <Routes>
        <Route path="/" element={<Navigate to="/login" replace />} />
        <Route path="/login" element={<LoginPage />} />

        <Route path="*" element={<NotFoundPage />} />
        <Route element={<MasterLayout />}>
          <Route path="/home" element={<>asdqwewq</>} />
        </Route>
      </Routes>
    </QueryClientProvider>
  );
}

export default App;

// test commit 1
// test commit 2
// test commit 3
