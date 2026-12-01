import api from "@/shared/lib/axios/api.client";

/*
 * H1 verified-record API (/api/form137/records). Every call returns the
 * server's record; the UI never treats an action as done before the server
 * confirms it. Errors are the api.client rejection {message, status, data}.
 */
const BASE = "/api/form137/records";

export const recordsApi = {
  create: async ({ extraction = null, requestId = null, clientRequestId = null } = {}) => {
    const body = {};
    if (extraction) body.extraction = extraction;
    if (requestId) body.request_id = String(requestId);
    if (clientRequestId) body.client_request_id = clientRequestId;
    const res = await api.post(BASE, body);
    return res.data;
  },
  get: async (id) => (await api.get(`${BASE}/${encodeURIComponent(id)}`)).data,
  patch: async (id, version, changes) =>
    (await api.patch(`${BASE}/${encodeURIComponent(id)}`, { version, changes })).data,
  approve: async (id, version) =>
    (await api.post(`${BASE}/${encodeURIComponent(id)}/approve`, { version })).data,
  reject: async (id, version, reason) =>
    (await api.post(`${BASE}/${encodeURIComponent(id)}/reject`, { version, reason })).data,
};

/** A stable idempotency key for one draft-creation attempt. */
export const newClientRequestId = () =>
  (globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(36).slice(2)}`)
    .replace(/[^A-Za-z0-9_-]/g, "")
    .slice(0, 64);
