// All calls to the backend go through here. The frontend only talks to the
// API (client-server); it never touches the databases directly.

// Same origin by default: the Vite dev server proxies /api to the backend
// (vite.config.js). Set VITE_API_URL only to call a backend elsewhere.
const BASE = (import.meta.env.VITE_API_URL || "") + "/api";

// Field names in validation errors -> labels the user sees on the forms.
const FIELD_LABELS = { user_name: "Name", email: "Email", password: "Password",
                       old_password: "Old password", new_password: "New password" };

// FastAPI sends either a string or, for invalid input (422), a list of
// {loc: ["body", "email"], msg: "..."}. Turn both into one readable line.
function formatDetail(detail) {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((e) => {
        const field = e.loc?.[e.loc.length - 1];
        const msg = String(e.msg ?? "is invalid").replace(/^Value error, /, "");
        return field && field !== "body" ? `${FIELD_LABELS[field] ?? field}: ${msg}` : msg;
      })
      .join("; ");
  }
  return JSON.stringify(detail);
}

export class ApiError extends Error {
  constructor(status, detail) {
    super(formatDetail(detail));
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

  let res;
  try {
    res = await fetch(BASE + path, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "Cannot reach the server. Is it running? (docker compose ps)");
  }
  if (res.status === 204) return null;
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    // proxy errors (backend restarting/down) come back without a JSON body
    const fallback = res.status >= 500 ? `Server error (${res.status}). Try again in a moment.` : res.statusText;
    throw new ApiError(res.status, data?.detail ?? fallback);
  }
  return data;
}
