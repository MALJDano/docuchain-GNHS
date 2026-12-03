import path from "path";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

import { resolveApiBaseUrl } from "./src/shared/lib/axios/apiBaseUrl.js";

// https://vite.dev/config/
export default defineConfig(({ command, mode }) => {
  if (command === "build") {
    // Staging readiness C: a build must name its own backend. There is no
    // default, so a staging or preview build can never reach production by
    // accident. loadEnv also reads VITE_* variables set by the hosting service.
    const env = loadEnv(mode, import.meta.dirname, "VITE_");
    const { error } = resolveApiBaseUrl({ ...env, PROD: true });
    if (error) {
      throw new Error(`[DocuChain] ${error.replace(" Requests are blocked.", "")} Build refused.`);
    }
  }

  return {
    plugins: [react(), tailwindcss()],
    resolve: {
      alias: {
        "@": path.resolve(import.meta.dirname, "./src"),
        src: path.resolve(import.meta.dirname, "./src"),
      },
    },
  };
});
