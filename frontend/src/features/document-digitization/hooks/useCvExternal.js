import api from "@/shared/lib/axios/api.client";
import { useMutation } from "@tanstack/react-query";

export const useCvExternal = () => {
  return useMutation({
    mutationFn: async (data) => {
      const formData = new FormData();

      formData.append("image", data.image);

      const response = await api.post("/api/cv-external", formData);

      return response.data;
    },
  });
};
