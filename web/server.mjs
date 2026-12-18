// Minimal static server for the built SPA (no dependencies).
// It also forwards /api/* to the API, so the browser only ever talks to this one address:
// no CORS settings are needed and a wrong API address shows up as a clear message.
import { createServer, request as httpRequest } from "node:http";
import { request as httpsRequest } from "node:https";
import { readFile, stat, writeFile } from "node:fs/promises";
import { extname, join, normalize } from "node:path";

const root = join(process.cwd(), "dist");
const port = process.env.PORT || 3000;

// API_URL may be given with or without https:// (Railway's ${{api.RAILWAY_PUBLIC_DOMAIN}} has none).
function apiBase(raw) {
  let v = (raw || "").trim().replace(/\/+$/, "");
  if (!v) return null;
  if (!/^https?:\/\//i.test(v)) v = (/^(localhost|127\.|[\w-]+\.railway\.internal)/i.test(v) ? "http://" : "https://") + v;
  try { return new URL(v); } catch { return null; }
}
const api = apiBase(process.env.API_URL);
if (!api) console.warn("API_URL is not set on this service: sign-in will not work. Set API_URL to the api service's address.");

// The app calls the API through this server, at /api.
await writeFile(join(root, "config.js"), `window.EMT_CONFIG = ${JSON.stringify({ apiUrl: "/api" })};\n`);

const types = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml",
  ".png": "image/png", ".ico": "image/x-icon", ".json": "application/json", ".woff2": "font/woff2" };
const security = {
  "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "strict-origin-when-cross-origin",
  "Strict-Transport-Security": "max-age=31536000",
};
const HOP = new Set(["connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailer", "transfer-encoding", "upgrade", "host"]);

function fail(res, status, message) {
  res.writeHead(status, { "Content-Type": "application/json", ...security });
  res.end(JSON.stringify({ detail: message }));
}

function proxy(req, res) {
  if (!api) return fail(res, 502, "The web service has no API_URL. In Railway: web service → Variables → API_URL = the api service's address, then Deploy.");
  const rest = req.url.slice(4) || "/"; // strip "/api"
  const target = new URL(api.pathname.replace(/\/$/, "") + (rest.startsWith("/") ? rest : "/" + rest), api);
  const headers = {};
  for (const [k, v] of Object.entries(req.headers)) if (!HOP.has(k)) headers[k] = v;
  const ip = req.socket.remoteAddress || "";
  headers["x-forwarded-for"] = req.headers["x-forwarded-for"] ? `${req.headers["x-forwarded-for"]}, ${ip}` : ip;
  headers["x-forwarded-proto"] = req.headers["x-forwarded-proto"] || "https";
  headers["x-forwarded-host"] = req.headers["host"] || "";
  const send = target.protocol === "https:" ? httpsRequest : httpRequest;
  const up = send(target, { method: req.method, headers, timeout: 120000 }, (r) => {
    const out = {};
    for (const [k, v] of Object.entries(r.headers)) if (!HOP.has(k)) out[k] = v;
    res.writeHead(r.statusCode || 502, out);
    r.pipe(res);
  });
  up.on("timeout", () => up.destroy(new Error("timeout")));
  up.on("error", (e) => {
    console.error(`API not reachable at ${api.origin}: ${e.message}`);
    if (!res.headersSent) fail(res, 502, `The web service cannot reach the API at ${api.origin}. Check API_URL on the web service and that the api service is running.`);
    else res.destroy();
  });
  req.pipe(up);
}

createServer(async (req, res) => {
  const url = req.url || "/";
  if (url === "/api" || url.startsWith("/api/") || url.startsWith("/api?")) return proxy(req, res);
  let p = normalize(decodeURIComponent(url.split("?")[0])).replace(/^(\.\.[/\\])+/, "");
  if (p === "/health") { res.writeHead(200, security); return res.end("ok"); }
  let file = join(root, p);
  try { if (!(await stat(file)).isFile()) throw 0; } catch { file = join(root, "index.html"); }
  if (!file.startsWith(root)) { res.writeHead(403); return res.end(); }
  const ext = extname(file);
  const cache = file.includes("/assets/") ? "public, max-age=31536000, immutable" : "no-cache";
  res.writeHead(200, { "Content-Type": types[ext] || "application/octet-stream", "Cache-Control": cache, ...security });
  res.end(await readFile(file));
}).listen(port, () => console.log(`web on :${port}, API ${api ? api.origin : "(not set)"} via /api`));
