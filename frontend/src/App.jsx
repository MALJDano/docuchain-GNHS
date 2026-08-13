import { Navigate, Route, Routes } from "react-router";
import LoginPage from "./features/account-management/pages/LoginPage";
import { QueryClientProvider } from "@tanstack/react-query";
import { queryClient } from "./shared/lib/tanstack-query/tanstack-query.client";

function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <Routes>
        <Route path="/" element={<Navigate to="/login" replace />} />
        <Route path="/login" element={<LoginPage />} />
      </Routes>
    </QueryClientProvider>
  );
}

export default App;
