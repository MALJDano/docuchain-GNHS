// import api from "@/shared/lib/axios/api.client";
// import { useMutation } from "@tanstack/react-query";

// export const useDigitize = () => {
//   return useMutation({
//     mutationFn: async (data) => {
//       const formData = new FormData();

//       formData.append("detail", String(data.detail));
//       formData.append("enable_hwr", String(data.enable_hwr));
//       formData.append("image", data.image);
//       formData.append("template", String(data.template));

//       //   const response = await api.post("/api/form137/extract", formData);
//       await new Promise((resolve) => setTimeout(resolve, 2000));

//       //   return response.data;
//       return true;
//     },
//   });
// };

import api from "@/shared/lib/axios/api.client";
import { useMutation } from "@tanstack/react-query";

export const useDigitize = () => {
  return useMutation({
    mutationFn: async (data) => {
      const formData = new FormData();

      formData.append("detail", String(data.detail));
      formData.append("enable_hwr", String(data.enable_hwr));
      formData.append("image", data.image);
      formData.append("template", String(data.template));
      if (data.mode) {
        formData.append("mode", String(data.mode));
      }
      if (data.auto_restore !== undefined) {
        formData.append("auto_restore", String(data.auto_restore));
      }

      const response = await api.post("/api/form137/extract", formData);

      return response.data;
    },
  });
};
