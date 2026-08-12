import { Navigate, Route, Routes } from "react-router";
import LoginPage from "./features/account-management/pages/LoginPage";

function App() {
  return (
    <Routes>
      <Route path="/" element={<Navigate to="/login" replace />} />
      <Route path="/login" element={<LoginPage />} />
    </Routes>
  );
}

export default App;
