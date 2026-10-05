import api from "@/shared/lib/axios/api.client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

export const useRequests = () => {
  return useQuery({
    queryKey: ["requests"],
    queryFn: async () => {
      const { data } = await api.get("/api/requests");
      return data;
    },
  });
};

export const useCreateRequest = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (data) => {
      const response = await api.post("/api/requests", data);
      return response.data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["requests"] });
    },
  });
};
