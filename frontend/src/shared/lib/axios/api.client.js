import axios from "axios";
import { toast } from "sonner";

const api = axios.create({
  // baseURL: "https://docuchain-backend-cu77.onrender.com",
  // baseURL: "https://docuchain-backend-v2.onrender.com",
  baseURL: import.meta.env.VITE_API_URL || "http://localhost:5001",
  // baseURL: "http://127.0.0.1:5001",
  withCredentials: true,

  xsrfCookieName: "csrf_access_token",
  xsrfHeaderName: "X-CSRF-TOKEN",
});

api.interceptors.request.use((config) => {
  const token = localStorage.getItem("docuchain_access_token");
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401 && !error.config?.skipAuthInterceptor) {
      toast.error("Unauthorized. Please log in.");
      // window.location.href = "/login";
    }

    return Promise.reject({
      message: error.response?.data?.message || "Something went wrong",
      status: error.response?.status,
    });
  },
);

export default api;
