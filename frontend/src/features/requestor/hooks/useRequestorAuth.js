import api from "@/shared/lib/axios/api.client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AxiosError } from "axios";

export const useRequestorLogin = () => {
  const queryClient = useQueryClient();

  return useMutation({
    // mutationFn: async () => {
    mutationFn: async (data) => {
      await queryClient.cancelQueries();
      queryClient.clear();

      const { data: response } = await api.post("/api/requestor/login", data);

      return response;
      // return true;
    },

    onSuccess: async () => {
      await queryClient.invalidateQueries({
        queryKey: ["me"],
      });
    },
  });
};

export const useVerifyRequestorOtp = () => {
  const queryClient = useQueryClient();

  return useMutation({
    // mutationFn: async () => {
    mutationFn: async (data) => {
      const { data: response } = await api.post(
        "/api/requestor/verify-otp",
        data,
      );
      if (response?.access_token) {
        localStorage.setItem("docuchain_access_token", response.access_token);
      }

      return response;
      // return true;
    },

    onSuccess: async () => {
      await queryClient.invalidateQueries({
        queryKey: ["me"],
      });
    },
  });
};

export const useMe = () => {
  return useQuery({
    queryKey: ["me"],

    queryFn: async () => {
      try {
        const { data } = await api.get("/api/auth/me", {
          skipAuthInterceptor: true,
        });
        return data;
      } catch (error) {
        if (
          error?.status === 401 ||
          (error instanceof AxiosError && error.response?.status === 401)
        ) {
          return null;
        }

        throw error;
      }
    },

    retry: false,
  });
};

export const useLogout = () => {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async () => {
      const { data } = await api.post("/api/auth/logout");
      return data;
    },

    onSuccess: async () => {
      localStorage.removeItem("docuchain_access_token");
      await queryClient.cancelQueries();
      queryClient.clear();
    },
  });
};
