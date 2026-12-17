import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, download, fmt } from "../api";
import { useAuth } from "../auth";
import { useEngagement } from "../hooks";
import { History } from "../components/History";
import { Badge, Drawer, ErrorBox, Modal, Tabs } from "../components/ui";

const STATUSES = ["Not requested", "Requested", "Received", "Partially received", "Not available"];

export default function Documents() {
  const { eid, data, approved } = useEngagement();
  const { has } = useAuth();
  const qc = useQueryClient();
  const [view, setView] = useState("all");
  const [sel, setSel] = useState<any>(null);
  const [adding, setAdding] = useState(false);
  const docs = useQuery({ queryKey: ["documents", eid, view], queryFn: () => api<any[]>(`/engagements/${eid}/documents?view=${view}`) });
  const refresh = () => qc.invalidateQueries({ queryKey: ["documents", eid] });
  const bank = data?.is_bank_user && !has("consultant", "lead_reviewer");
  return (
    <>
      <div className="topbar">
        <div><h1>{bank ? "Bank portal: information requests" : "Document register"}</h1>
          <p className="muted">One list for every document: requested, received and cited. {bank ? "Upload files or mark an item Not available with a comment." : "Saved views replace the old A6 / A4 / A8 sheets."}</p></div>
        <div className="row">
          <button onClick={() => download(`/engagements/${eid}/requests.xlsx`, "requests.xlsx")}>Export open requests (Excel)</button>
          {!bank && <button className="primary" disabled={approved(1)} onClick={() => setAdding(true)}>Add request</button>}
        </div>
      </div>
      <Tabs value={view} onChange={setView} tabs={[["all", "All files"], ["open", "Open requests"], ["evidence", "Evidence used"]]} />
      <ErrorBox error={docs.error} />
      <div className="tablewrap">
        <table>
          <thead><tr><th>Code</th><th>Req.</th><th>Title</th><th>Status</th><th>Priority</th><th>Owner</th><th>Due</th><th>Files</th><th className="num">Times cited</th></tr></thead>
          <tbody>
            {(docs.data || []).map((d) => (
              <tr key={d.id} className="click" onClick={() => setSel(d)}>
                <td>{d.code}</td><td>{d.request_code}</td><td>{d.title}</td><td><Badge v={d.status} /></td><td>{d.priority}</td>
                <td>{d.bank_owner || "–"}</td><td>{fmt.d(d.due_at)}</td><td>{d.versions.length ? `v${d.versions.length}` : "–"}</td><td className="num">{d.times_cited}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {sel && <DocDrawer eid={eid} doc={(docs.data || []).find((x) => x.id === sel.id) || sel} bank={!!bank} readOnly={approved(1)} onClose={() => setSel(null)} onChange={refresh} />}
      {adding && <AddDoc eid={eid} onClose={() => setAdding(false)} onDone={() => { setAdding(false); refresh(); }} />}
    </>
  );
}

function AddDoc({ eid, onClose, onDone }: any) {
  const [f, setF] = useState<any>({ priority: "Medium", status: "Requested" });
  const m = useMutation({ mutationFn: () => api(`/engagements/${eid}/documents`, { body: f }), onSuccess: onDone });
  return (
    <Modal title="Add information request" onClose={onClose}>
      <ErrorBox error={m.error} />
      <div className="field"><label>Title</label><input value={f.title || ""} onChange={(e) => setF({ ...f, title: e.target.value })} /></div>
      <div className="grid g2">
        <div className="field"><label>Priority</label><select value={f.priority} onChange={(e) => setF({ ...f, priority: e.target.value })}>{["High", "Medium", "Low"].map((x) => <option key={x}>{x}</option>)}</select></div>
        <div className="field"><label>Bank owner</label><input value={f.bank_owner || ""} onChange={(e) => setF({ ...f, bank_owner: e.target.value })} /></div>
      </div>
      <div className="field"><label>Purpose</label><textarea value={f.purpose || ""} onChange={(e) => setF({ ...f, purpose: e.target.value })} /></div>
      <button className="primary" disabled={!f.title} onClick={() => m.mutate()}>Add</button>
    </Modal>
  );
}

function DocDrawer({ eid, doc, bank, readOnly, onClose, onChange }: any) {
  const [tab, setTab] = useState("details");
  const [f, setF] = useState<any>({ status: doc.status, readability: doc.readability, priority: doc.priority, bank_owner: doc.bank_owner, comment: doc.comment, due_at: doc.due_at?.slice(0, 10) });
  const file = useRef<HTMLInputElement>(null);
  const save = useMutation({
    mutationFn: () => api(`/documents/${doc.id}`, { method: "PATCH", body: bank ? { status: f.status, comment: f.comment, row_version: doc.row_version } : { ...f, due_at: f.due_at || null, row_version: doc.row_version } }),
    onSuccess: onChange,
  });
  const up = useMutation({
    mutationFn: (file: File) => { const fd = new FormData(); fd.append("file", file); return api(`/documents/${doc.id}/upload`, { form: fd }); },
    onSuccess: onChange,
  });
  return (
    <Drawer title={`${doc.code} · ${doc.title}`} onClose={onClose}>
      <Tabs value={tab} onChange={setTab} tabs={[["details", "Details"], ["files", `Files (${doc.versions.length})`], ["history", "History"]]} />
      <ErrorBox error={save.error || up.error} />
      {tab === "details" && (
        <>
          <p className="muted">{doc.purpose}</p>
          <div className="grid g2">
            <div className="field"><label>Status</label><select value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>
              {(bank ? ["Received", "Partially received", "Not available", doc.status] : STATUSES).filter((v, i, a) => a.indexOf(v) === i).map((s) => <option key={s}>{s}</option>)}</select></div>
            {!bank && <div className="field"><label>Readability</label><select value={f.readability || ""} onChange={(e) => setF({ ...f, readability: e.target.value || null })}>
              <option value="">–</option>{["Full", "Partial", "Not readable"].map((s) => <option key={s}>{s}</option>)}</select></div>}
            {!bank && <div className="field"><label>Priority</label><select value={f.priority} onChange={(e) => setF({ ...f, priority: e.target.value })}>{["High", "Medium", "Low"].map((x) => <option key={x}>{x}</option>)}</select></div>}
            {!bank && <div className="field"><label>Bank owner</label><input value={f.bank_owner || ""} onChange={(e) => setF({ ...f, bank_owner: e.target.value })} /></div>}
            {!bank && <div className="field"><label>Due date</label><input type="date" value={f.due_at || ""} onChange={(e) => setF({ ...f, due_at: e.target.value })} /></div>}
          </div>
          <div className="field"><label>Comment</label><textarea value={f.comment || ""} onChange={(e) => setF({ ...f, comment: e.target.value })} /></div>
          <p className="small muted">Requested {fmt.d(doc.requested_at)} · received {fmt.d(doc.received_at)} · cited {doc.times_cited} times</p>
          <button className="primary" disabled={readOnly && !bank} onClick={() => save.mutate()}>Save</button>
        </>
      )}
      {tab === "files" && (
        <>
          <p className="small muted">A newer upload creates a new version; old versions are kept, each with its SHA-256 hash. Citations keep pointing to the version they cite.</p>
          <input ref={file} type="file" style={{ display: "none" }} onChange={(e) => e.target.files?.[0] && up.mutate(e.target.files[0])} />
          <button className="primary" onClick={() => file.current?.click()} disabled={up.isPending}>{up.isPending ? "Uploading…" : "Upload new version"}</button>
          <table style={{ marginTop: 12 }}><thead><tr><th>Version</th><th>File</th><th>Size</th><th>Uploaded</th><th>SHA-256</th><th /></tr></thead>
            <tbody>{[...doc.versions].reverse().map((v: any) => (
              <tr key={v.id}><td>v{v.version_no}</td><td>{v.filename}</td><td>{(v.size / 1024).toFixed(1)} KB</td><td>{fmt.dt(v.created_at)}</td>
                <td className="small" title={v.sha256}>{v.sha256.slice(0, 12)}…</td><td><button className="link" onClick={() => download(`/document-versions/${v.id}/download`, v.filename)}>Download</button></td></tr>
            ))}</tbody></table>
        </>
      )}
      {tab === "history" && <History objectId={doc.id} />}
      <span hidden>{eid}</span>
    </Drawer>
  );
}
