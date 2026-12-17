// Minimal static server for the built SPA (no dependencies).
// Writes /config.js from API_URL at start, so one image works in every Railway environment.
import { createServer } from "node:http";
import { readFile, stat, writeFile } from "node:fs/promises";
import { extname, join, normalize } from "node:path";

const root = join(process.cwd(), "dist");
const port = process.env.PORT || 3000;
const apiUrl = process.env.API_URL || "http://localhost:8000";
await writeFile(join(root, "config.js"), `window.EMT_CONFIG = ${JSON.stringify({ apiUrl })};\n`);

const types = { ".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml",
  ".png": "image/png", ".ico": "image/x-icon", ".json": "application/json", ".woff2": "font/woff2" };
const security = {
  "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "strict-origin-when-cross-origin",
  "Strict-Transport-Security": "max-age=31536000",
};

createServer(async (req, res) => {
  let p = normalize(decodeURIComponent((req.url || "/").split("?")[0])).replace(/^(\.\.[/\\])+/, "");
  if (p === "/health") { res.writeHead(200, security); return res.end("ok"); }
  let file = join(root, p);
  try { if (!(await stat(file)).isFile()) throw 0; } catch { file = join(root, "index.html"); }
  if (!file.startsWith(root)) { res.writeHead(403); return res.end(); }
  const ext = extname(file);
  const cache = file.includes("/assets/") ? "public, max-age=31536000, immutable" : "no-cache";
  res.writeHead(200, { "Content-Type": types[ext] || "application/octet-stream", "Cache-Control": cache, ...security });
  res.end(await readFile(file));
}).listen(port, () => console.log(`web on :${port}, API ${apiUrl}`));
