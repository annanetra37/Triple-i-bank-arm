import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api";
import { ErrorBox } from "./ui";

/** Citation picker: document version + page (+ quote). Free-text sources are not allowed (US-5.6). */
export function Citations({ eid, objectType, objectId, field, readOnly }: {
  eid: string; objectType: string; objectId: string; field: string; readOnly?: boolean;
}) {
  const qc = useQueryClient();
  const cites = useQuery({ queryKey: ["citations", objectId], queryFn: () => api<any[]>(`/engagements/${eid}/citations?object_id=${objectId}`) });
  const docs = useQuery({ queryKey: ["documents", eid, "all"], queryFn: () => api<any[]>(`/engagements/${eid}/documents`) });
  const [open, setOpen] = useState(false);
  const [vid, setVid] = useState("");
  const [page, setPage] = useState("");
  const [quote, setQuote] = useState("");
  const add = useMutation({
    mutationFn: () => api(`/engagements/${eid}/citations`, { body: { object_type: objectType, object_id: objectId, field, document_version_id: vid, page, quote } }),
    onSuccess: () => { setOpen(false); setVid(""); setPage(""); setQuote(""); qc.invalidateQueries({ queryKey: ["citations", objectId] }); qc.invalidateQueries({ queryKey: ["topics", eid] }); },
  });
  const del = useMutation({
    mutationFn: (id: string) => api(`/citations/${id}`, { method: "DELETE" }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["citations", objectId] }); qc.invalidateQueries({ queryKey: ["topics", eid] }); },
  });
  const mine = (cites.data || []).filter((c) => c.field === field);
  const versions = (docs.data || []).flatMap((d) => d.versions.map((v: any) => ({ ...v, label: `${d.code} ${d.title} · v${v.version_no} (${v.filename})` })));
  return (
    <div className="small">
      {mine.map((c) => (
        <div key={c.id} className="row" style={{ marginBottom: 4 }}>
          <span>📄 {c.document_code} v{c.version_no}, p.{c.page || "–"}{c.quote ? ` “${c.quote}”` : ""}</span>
          {c.newer_version_available && <span className="badge b-warning" title="A newer version was uploaded; this citation still points to the old one">newer version available</span>}
          {!readOnly && <button className="link" onClick={() => del.mutate(c.id)}>remove</button>}
        </div>
      ))}
      {mine.length === 0 && <span className="muted">No citation. </span>}
      {!readOnly && !open && <button className="link" onClick={() => setOpen(true)}>+ cite a document</button>}
      {open && (
        <div className="card" style={{ marginTop: 6 }}>
          <ErrorBox error={add.error} />
          {versions.length === 0 && <p className="muted">No uploaded files yet. Upload evidence in Documents first.</p>}
          <div className="field"><label>Document version</label>
            <select value={vid} onChange={(e) => setVid(e.target.value)}>
              <option value="">Choose…</option>
              {versions.map((v) => <option key={v.id} value={v.id}>{v.label}</option>)}
            </select></div>
          <div className="grid g2">
            <div className="field"><label>Page</label><input value={page} onChange={(e) => setPage(e.target.value)} /></div>
            <div className="field"><label>Quote or note (optional)</label><input value={quote} onChange={(e) => setQuote(e.target.value)} /></div>
          </div>
          <div className="row"><button className="primary" disabled={!vid} onClick={() => add.mutate()}>Add citation</button><button onClick={() => setOpen(false)}>Cancel</button></div>
        </div>
      )}
    </div>
  );
}
