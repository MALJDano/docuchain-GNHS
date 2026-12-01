// node --test src/shared/lib/axios/apiBaseUrl.test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";

import { PRODUCTION_API_URL, resolveApiBaseUrl } from "./apiBaseUrl.js";

test("production build keeps the deployed default and honours VITE_API_URL", () => {
  assert.deepEqual(resolveApiBaseUrl({ PROD: true }), { baseURL: PRODUCTION_API_URL, error: null });
  assert.equal(resolveApiBaseUrl({ PROD: true, VITE_API_URL: "https://api.example.test" }).baseURL,
    "https://api.example.test");
});

test("development without VITE_API_URL is blocked (never falls back to production)", () => {
  const r = resolveApiBaseUrl({ DEV: true });
  assert.equal(r.baseURL, null);
  assert.match(r.error, /not configured/);
});

test("development accepts local hosts only", () => {
  for (const u of ["http://localhost:5001", "http://127.0.0.1:5001", "http://[::1]:5001"]) {
    assert.deepEqual(resolveApiBaseUrl({ DEV: true, VITE_API_URL: u }), { baseURL: u, error: null }, u);
  }
  const prod = resolveApiBaseUrl({ DEV: true, VITE_API_URL: PRODUCTION_API_URL });
  assert.equal(prod.baseURL, null);
  assert.match(prod.error, /non-local/);
  assert.equal(resolveApiBaseUrl({ DEV: true, VITE_API_URL: "not a url" }).baseURL, null);
});

test("remote test server in development needs the explicit opt-in", () => {
  const r = resolveApiBaseUrl({ DEV: true, VITE_API_URL: "https://test.internal.example", VITE_ALLOW_REMOTE_API: "true" });
  assert.equal(r.baseURL, "https://test.internal.example");
  assert.equal(resolveApiBaseUrl({ DEV: true, VITE_API_URL: "https://test.internal.example",
    VITE_ALLOW_REMOTE_API: "1" }).baseURL, null);
});
