import { useState } from "react";
import { useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api, download, fmt } from "../api";
import { useAuth } from "../auth";
import { ErrorBox, Info } from "../components/ui";

const show = (v: any) => (v === null || v === undefined ? "∅" : typeof v === "object" ? JSON.stringify(v).slice(0, 120) : String(v));
const ACTIONS = ["create", "update", "archive", "restore", "status_change", "approve", "reopen", "login", "login_failed", "logout", "upload", "download", "export", "run", "release", "view_sensitive", "forbidden"];

export default function AuditLog() {
  const { eid } = useParams();
  const { has } = useAuth();
  const [f, setF] = useState<any>({});
  const params = new URLSearchParams();
  if (eid) params.set("engagement_id", eid);
  Object.entries(f).forEach(([k, v]: any) => v && params.set(k, v));
  const q = useQuery({ queryKey: ["audit", params.toString()], queryFn: () => api<any[]>(`/audit?${params}`) });
  const verify = useQuery({ queryKey: ["verify"], queryFn: () => api("/audit/verify"), enabled: has("admin", "auditor") && !eid });
  return (
    <>
      <div className="topbar">
        <div><h1>{eid ? "Engagement history" : "Audit log"} <Info term="audit" /></h1>
          <p className="muted">Every action is recorded permanently: who, when, what (old → new), why, from which IP and request. The table is append-only and hash-chained.</p></div>
        <button onClick={() => download(`/audit/export.csv?${params}`, "audit.csv")}>Export CSV</button>
      </div>
      {verify.data && <div className={`alert ${verify.data.ok ? "ok" : "err"}`}>Hash chain {verify.data.ok ? "verified" : `BROKEN at event ${verify.data.broken_at_seq}`}: {verify.data.events_checked} events checked.</div>}
      <div className="card grid g4">
        <div className="field"><label>User email</label><input value={f.user_email || ""} onChange={(e) => setF({ ...f, user_email: e.target.value })} /></div>
        <div className="field"><label>Action</label><select value={f.action || ""} onChange={(e) => setF({ ...f, action: e.target.value })}><option value="">All</option>{ACTIONS.map((a) => <option key={a}>{a}</option>)}</select></div>
        <div className="field"><label>Object type</label><input value={f.object_type || ""} placeholder="scoring_row, document…" onChange={(e) => setF({ ...f, object_type: e.target.value })} /></div>
        <div className="field"><label>From date</label><input type="date" value={f.date_from || ""} onChange={(e) => setF({ ...f, date_from: e.target.value })} /></div>
      </div>
      <ErrorBox error={q.error} />
      <div className="tablewrap">
        <table>
          <thead><tr><th>#</th><th>When</th><th>User</th><th>Action</th><th>Object</th><th>Field</th><th>Old → new</th><th>Reason</th></tr></thead>
          <tbody>{(q.data || []).map((e) => (
            <tr key={e.id}><td className="small">{e.seq}</td><td className="small">{fmt.dt(e.ts)}</td><td className="small">{e.user_email || "system"}</td><td>{e.action}</td>
              <td className="small">{e.object_type} {e.object_code && <b>{e.object_code}</b>}</td><td className="small">{e.field || ""}</td>
              <td className="small">{e.field ? <><span className="chg">{show(e.old_value)}</span> → <span className="chg">{show(e.new_value)}</span></> : ""}</td><td className="small">{e.reason || ""}</td></tr>
          ))}</tbody>
        </table>
      </div>
      <p className="small muted">Showing the latest 200 events for these filters. Export CSV for the full set.</p>
    </>
  );
}
