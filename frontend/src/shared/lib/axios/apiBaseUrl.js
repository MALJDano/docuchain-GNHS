/*
 * API base URL resolution (H3 development safety). Pure - tested with
 * `node --test` (apiBaseUrl.test.mjs).
 *
 *   production build  VITE_API_URL if set, else the deployed backend (unchanged behaviour)
 *   development       VITE_API_URL is REQUIRED and must point to a local host
 *                     (localhost / 127.0.0.1 / ::1). A remote URL needs the explicit
 *                     opt-in VITE_ALLOW_REMOTE_API=true. Otherwise every request is
 *                     refused before it leaves the browser, so local development
 *                     can never reach production records by accident.
 */

export const PRODUCTION_API_URL = "https://docuchain-backend-v2.onrender.com";

const LOCAL_HOSTS = new Set(["localhost", "127.0.0.1", "[::1]", "::1"]);

export function resolveApiBaseUrl(env = {}) {
  const configured = String(env.VITE_API_URL || "").trim();
  const isDev = Boolean(env.DEV) && !env.PROD;

  if (!isDev) return { baseURL: configured || PRODUCTION_API_URL, error: null };

  if (!configured) {
    return {
      baseURL: null,
      error:
        "Development API is not configured. Copy frontend/.env.example to frontend/.env and set " +
        "VITE_API_URL to your local backend (for example http://localhost:5001). Requests are blocked.",
    };
  }
  let host;
  try {
    host = new URL(configured).hostname;
  } catch {
    return { baseURL: null, error: `VITE_API_URL is not a valid URL. Requests are blocked.` };
  }
  if (!LOCAL_HOSTS.has(host) && env.VITE_ALLOW_REMOTE_API !== "true") {
    return {
      baseURL: null,
      error:
        `VITE_API_URL points to a non-local backend (${host}) during development. ` +
        "Use a local backend, or set VITE_ALLOW_REMOTE_API=true if this is an isolated test server " +
        "(never production). Requests are blocked.",
    };
  }
  return { baseURL: configured, error: null };
}
