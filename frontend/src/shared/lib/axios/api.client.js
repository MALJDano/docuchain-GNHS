import axios from "axios";
import { toast } from "sonner";

import { resolveApiBaseUrl } from "./apiBaseUrl";

// Production builds keep the deployed default; development must name a local
// backend explicitly, otherwise requests are refused (see apiBaseUrl.js).
const { baseURL, error: configError } = resolveApiBaseUrl(import.meta.env);

if (configError) {
  console.error(`[DocuChain] ${configError}`);
}

const api = axios.create({
  baseURL: baseURL || undefined,
  withCredentials: true,

  xsrfCookieName: "csrf_access_token",
  xsrfHeaderName: "X-CSRF-TOKEN",
});

api.interceptors.request.use((config) => {
  if (configError) {
    // Fail safely: nothing is sent anywhere.
    return Promise.reject({ kind: "config", message: configError, status: undefined });
  }
  const token = localStorage.getItem("docuchain_access_token");
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error?.kind === "config") {
      toast.error(error.message, { id: "docuchain-api-config" });
      return Promise.reject(error);
    }
    if (error.response?.status === 401 && !error.config?.skipAuthInterceptor) {
      toast.error("Unauthorized. Please log in.");
    }

    return Promise.reject({
      message: error.response?.data?.message || "Something went wrong",
      status: error.response?.status,
      // Response body (e.g. 409 current_version, 422 approval problems).
      data: error.response?.data,
    });
  },
);

export default api;
