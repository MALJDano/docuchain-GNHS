import api from "@/shared/lib/axios/api.client";
import { useQuery } from "@tanstack/react-query";

export const useRequests = () => {
  return useQuery({
    queryKey: ["requests"],
    queryFn: async () => {
      const { data } = await api.get("/api/requests");
      return data;
    },
  });
};
