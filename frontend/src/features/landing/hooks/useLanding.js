import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import api from "@/shared/lib/axios/api.client";

export function useLanding() {
  return useQuery({
    queryKey: ["landing"],
    queryFn: async () => {
      const { data } = await api.get("/api/landing", {
        skipAuthInterceptor: true,
      });
      return data;
    },
    staleTime: 0,
    refetchOnWindowFocus: "always",
    retry: 1,
  });
}

export function useSaveLanding() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (content) => {
      const { data } = await api.put("/api/landing", content);
      return data;
    },
    onSuccess: async (content) => {
      queryClient.setQueryData(["landing"], content);
      await queryClient.invalidateQueries({ queryKey: ["landing"] });
    },
  });
}
