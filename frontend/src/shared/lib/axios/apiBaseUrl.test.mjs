// node --test src/shared/lib/axios/apiBaseUrl.test.mjs
import assert from "node:assert/strict";
import { test } from "node:test";

import { resolveApiBaseUrl } from "./apiBaseUrl.js";

const REMOTE = "https://api.example.test";

test("production build uses VITE_API_URL", () => {
  assert.deepEqual(resolveApiBaseUrl({ PROD: true, VITE_API_URL: REMOTE }), { baseURL: REMOTE, error: null });
});

test("production build without VITE_API_URL is blocked (no fallback to a production backend)", () => {
  for (const env of [{ PROD: true }, { PROD: true, VITE_API_URL: "  " }]) {
    const r = resolveApiBaseUrl(env);
    assert.equal(r.baseURL, null);
    assert.match(r.error, /not set/);
  }
});

test("production build requires https except for a local preview", () => {
  const r = resolveApiBaseUrl({ PROD: true, VITE_API_URL: "http://api.example.test" });
  assert.equal(r.baseURL, null);
  assert.match(r.error, /https/);
  assert.equal(resolveApiBaseUrl({ PROD: true, VITE_API_URL: "not a url" }).baseURL, null);
  assert.equal(resolveApiBaseUrl({ PROD: true, VITE_API_URL: "http://localhost:5001" }).baseURL,
    "http://localhost:5001");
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
  const prod = resolveApiBaseUrl({ DEV: true, VITE_API_URL: REMOTE });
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
