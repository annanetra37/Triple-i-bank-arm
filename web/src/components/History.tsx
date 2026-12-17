import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, fmt } from "../api";

const show = (v: any) => (v === null || v === undefined ? "∅" : typeof v === "object" ? JSON.stringify(v) : String(v));

/** History tab for any record: who changed what, when and why (US-2.5). */
export function History({ objectId }: { objectId: string }) {
  const [field, setField] = useState("");
  const q = useQuery({
    queryKey: ["history", objectId, field],
    queryFn: () => api<any[]>(`/audit/history/${objectId}${field ? `?field=${field}` : ""}`),
  });
  const fields = Array.from(new Set((q.data || []).map((e) => e.field).filter(Boolean)));
  return (
    <div>
      <div className="row" style={{ marginBottom: 10 }}>
        <label style={{ margin: 0 }}>Filter by field</label>
        <select value={field} onChange={(e) => setField(e.target.value)} style={{ width: 220 }}>
          <option value="">All fields</option>
          {fields.map((f) => <option key={f}>{f}</option>)}
        </select>
      </div>
      {q.isLoading && <p className="muted">Loading…</p>}
      {q.data && q.data.length === 0 && <p className="muted">No history yet.</p>}
      <div className="timeline">
        {(q.data || []).map((e) => (
          <div className="ev" key={e.id}>
            <div className="h">{fmt.dt(e.ts)} · {e.user_email || "system"} · <b>{e.action}</b></div>
            {e.field ? (
              <div><b>{e.field}</b>: <span className="chg">{show(e.old_value)}</span> → <span className="chg">{show(e.new_value)}</span></div>
            ) : e.action === "create" ? <div className="muted small">Record created</div> : null}
            {e.reason && <div className="small">Reason: <i>{e.reason}</i></div>}
          </div>
        ))}
      </div>
    </div>
  );
}
