declare global {
  interface Window {
    EMT_CONFIG?: { apiUrl: string };
  }
}

export const API_URL = (window.EMT_CONFIG?.apiUrl || "http://localhost:8000").replace(/\/$/, "");

export class ApiError extends Error {
  status: number;
  detail: any;
  constructor(status: number, detail: any) {
    super(typeof detail === "string" ? detail : detail?.message || JSON.stringify(detail));
    this.status = status;
    this.detail = detail;
  }
  get reasonRequired(): string[] | null {
    return this.status === 422 && this.detail && typeof this.detail === "object" && this.detail.reason_required
      ? this.detail.reason_required
      : null;
  }
}

const store = {
  get access() { return localStorage.getItem("emt_access"); },
  get refresh() { return localStorage.getItem("emt_refresh"); },
  set(a: string, r: string) { localStorage.setItem("emt_access", a); localStorage.setItem("emt_refresh", r); },
  clear() { localStorage.removeItem("emt_access"); localStorage.removeItem("emt_refresh"); },
};
export const tokens = store;

// Reason prompt hook, installed by <ReasonProvider/>.
let askReason: ((fields: string[], message?: string) => Promise<string | null>) | null = null;
export function setReasonAsker(fn: typeof askReason) { askReason = fn; }

async function refreshTokens(): Promise<boolean> {
  if (!store.refresh) return false;
  const r = await fetch(`${API_URL}/auth/refresh`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ refresh_token: store.refresh }),
  });
  if (!r.ok) return false;
  const j = await r.json();
  store.set(j.access_token, j.refresh_token);
  return true;
}

type Opts = { method?: string; body?: any; reason?: string; form?: FormData; raw?: boolean };

export async function api<T = any>(path: string, opts: Opts = {}, retried = false): Promise<T> {
  const headers: Record<string, string> = {};
  if (store.access) headers["Authorization"] = `Bearer ${store.access}`;
  if (opts.reason) headers["X-Reason"] = encodeURIComponent(opts.reason);
  let body: any = undefined;
  if (opts.form) body = opts.form;
  else if (opts.body !== undefined) { headers["Content-Type"] = "application/json"; body = JSON.stringify(opts.body); }
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, { method: opts.method || (body ? "POST" : "GET"), headers, body });
  } catch {
    throw new ApiError(0, "Cannot reach the server. Check your internet connection and try again. "
      + "If it keeps happening, the toolkit's back end is down or not connected: tell your administrator.");
  }
  if (res.status === 401 && !retried && path !== "/auth/login" && (await refreshTokens())) {
    return api<T>(path, opts, true);
  }
  if (!res.ok) {
    let detail: any = res.statusText;
    try { detail = (await res.json()).detail; } catch { /* not json */ }
    const err = new ApiError(res.status, detail);
    if (err.reasonRequired && !opts.reason && askReason) {
      const reason = await askReason(err.reasonRequired, detail?.message);
      if (reason) return api<T>(path, { ...opts, reason }, retried);
    }
    if (res.status === 401 && path !== "/auth/login") { store.clear(); window.location.href = "/login"; }
    if (res.status === 403 && detail === "two_factor_setup_required" && window.location.pathname !== "/account") {
      window.location.href = "/account?setup2fa=1";
    }
    throw err;
  }
  if (opts.raw) return res as any;
  const ct = res.headers.get("content-type") || "";
  return (ct.includes("application/json") ? res.json() : res.text()) as Promise<T>;
}

export async function download(path: string, fallbackName = "download") {
  const res: Response = await api(path, { raw: true });
  const ct = res.headers.get("content-type") || "";
  if (ct.includes("application/json")) {
    const j = await res.json();
    if (j.url) { window.open(j.url, "_blank"); return; }
  }
  const blob = await res.blob();
  const cd = res.headers.get("content-disposition") || "";
  const m = /filename="?([^";]+)"?/.exec(cd);
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = m ? m[1] : fallbackName;
  a.click();
  URL.revokeObjectURL(a.href);
}

export const fmt = {
  num: (v: any, d = 2) => (v === null || v === undefined ? "–" : Number(v).toFixed(d)),
  amd: (v: any) => (v === null || v === undefined || v === "" ? "–" : Math.round(Number(v)).toLocaleString("en-US")),
  bn: (v: any) => (v === null || v === undefined ? "–" : (Number(v) / 1e9).toFixed(2) + " bn"),
  pct: (v: any) => (v === null || v === undefined ? "–" : (Number(v) * 100).toFixed(1) + "%"),
  dt: (v: any) => (v ? new Date(v).toLocaleString() : "–"),
  d: (v: any) => (v ? new Date(v).toLocaleDateString() : "–"),
};
