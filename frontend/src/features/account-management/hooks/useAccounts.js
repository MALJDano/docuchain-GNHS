import api from "@/shared/lib/axios/api.client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

export const useAccounts = () => {
  return useQuery({
    queryKey: ["accounts"],
    queryFn: async () => {
      const { data } = await api.get("/api/users");
      return data;
    },
  });
};

export const useCreateAccount = () => {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (data) => {
      const response = await api.post("/api/users/create", data);
      return response.data;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["accounts"] });
    },
  });
};

// export const useUpdateAccount = () => {
//   const queryClient = useQueryClient();
//   return useMutation({
//     mutationFn: async ({ id, ...data }) => {
//       const response = await api.put(`/api/users/${id}`, data);
//       return response.data;
//     },
//     onSuccess: async () => {
//       await queryClient.invalidateQueries({ queryKey: ["accounts"] });
//     },
//   });
// };
