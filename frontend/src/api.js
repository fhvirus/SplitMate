// All calls to the backend go through here. The frontend only talks to the
// API (client-server); it never touches the databases directly.

// Same origin by default: the Vite dev server proxies /api to the backend
// (vite.config.js). Set VITE_API_URL only to call a backend elsewhere.
const BASE = (import.meta.env.VITE_API_URL || "") + "/api";

export class ApiError extends Error {
  constructor(status, detail) {
    super(typeof detail === "string" ? detail : JSON.stringify(detail));
    this.status = status;
  }
  // 409 on edit = someone else changed the record (optimistic locking)
  get isConflict() {
    return this.status === 409;
  }
}

export function getToken() {
  return localStorage.getItem("token");
}

export function setToken(token) {
  if (token) localStorage.setItem("token", token);
  else localStorage.removeItem("token");
}

export async function api(path, { method = "GET", body } = {}) {
  const headers = { "Content-Type": "application/json" };
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;

  const res = await fetch(BASE + path, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (res.status === 204) return null;
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(res.status, data?.detail ?? res.statusText);
  return data;
}
