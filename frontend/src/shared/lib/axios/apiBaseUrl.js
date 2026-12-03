/*
 * API base URL resolution (H3 development safety, staging readiness C). Pure -
 * tested with `node --test` (apiBaseUrl.test.mjs).
 *
 *   production build  VITE_API_URL is REQUIRED and must be https (or a local host,
 *                     for `vite preview`). There is no built-in default: a build
 *                     without it is refused (vite.config.js) and, at runtime,
 *                     every request is blocked, so a staging or preview build
 *                     can never fall back to the production backend.
 *   development       VITE_API_URL is REQUIRED and must point to a local host
 *                     (localhost / 127.0.0.1 / ::1). A remote URL needs the explicit
 *                     opt-in VITE_ALLOW_REMOTE_API=true. Otherwise every request is
 *                     refused before it leaves the browser, so local development
 *                     can never reach production records by accident.
 */

const LOCAL_HOSTS = new Set(["localhost", "127.0.0.1", "[::1]", "::1"]);

function productionBaseUrl(configured) {
  if (!configured) {
    return {
      baseURL: null,
      error: "VITE_API_URL is not set for this build. Set it to this deployment's backend. Requests are blocked.",
    };
  }
  let url;
  try {
    url = new URL(configured);
  } catch {
    return { baseURL: null, error: "VITE_API_URL is not a valid URL. Requests are blocked." };
  }
  if (url.protocol !== "https:" && !LOCAL_HOSTS.has(url.hostname)) {
    return { baseURL: null, error: "VITE_API_URL must use https. Requests are blocked." };
  }
  return { baseURL: configured, error: null };
}

export function resolveApiBaseUrl(env = {}) {
  const configured = String(env.VITE_API_URL || "").trim();
  const isDev = Boolean(env.DEV) && !env.PROD;

  if (!isDev) return productionBaseUrl(configured);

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
