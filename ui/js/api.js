// Thin client for the local NEXORA API (loopback only).
const TOKEN_KEY = "nx-admin-token";

export class ApiError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}

export const auth = {
  get token() { return sessionStorage.getItem(TOKEN_KEY); },
  set token(v) { v ? sessionStorage.setItem(TOKEN_KEY, v) : sessionStorage.removeItem(TOKEN_KEY); },
};

async function request(method, path, body) {
  const headers = { "Accept": "application/json" };
  if (auth.token) headers["X-Nexora-Token"] = auth.token;
  let payload;
  if (body instanceof FormData) payload = body;
  else if (body !== undefined) { headers["Content-Type"] = "application/json"; payload = JSON.stringify(body); }
  let res;
  try {
    res = await fetch(path, { method, headers, body: payload, cache: "no-store" });
  } catch (e) {
    throw new ApiError(0, "Service NEXORA injoignable");
  }
  let data = null;
  const text = await res.text();
  try { data = text ? JSON.parse(text) : null; } catch { data = { detail: text }; }
  if (!res.ok) {
    let msg = (data && data.detail) || res.statusText;
    if (Array.isArray(msg)) msg = msg.map(d => d.msg).join(", ");
    throw new ApiError(res.status, msg);
  }
  return data;
}

export const api = {
  get: (p) => request("GET", p),
  post: (p, b = {}) => request("POST", p, b),
  patch: (p, b) => request("PATCH", p, b),
  del: (p) => request("DELETE", p),
};

/** Poll a background job until it finishes. */
export async function trackJob(job, onUpdate) {
  let j = job;
  while (j.status === "queued" || j.status === "running") {
    onUpdate && onUpdate(j);
    await new Promise(r => setTimeout(r, 700));
    j = await api.get(`/api/jobs/${job.id}`);
  }
  onUpdate && onUpdate(j);
  if (j.status === "failed") throw new ApiError(500, j.error || "échec");
  return j;
}

export function fmtBytes(b) {
  if (b == null) return "—";
  const u = ["o", "Ko", "Mo", "Go", "To"];
  let i = 0;
  while (b >= 1024 && i < u.length - 1) { b /= 1024; i++; }
  return `${b.toFixed(b >= 100 || i === 0 ? 0 : 1)} ${u[i]}`;
}

export function fmtDuration(s) {
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
  return d ? `${d} j ${h} h` : h ? `${h} h ${m} min` : `${m} min`;
}

export function fmtDate(ts) {
  return new Date(ts * 1000).toLocaleString("fr-FR", { dateStyle: "short", timeStyle: "short" });
}
