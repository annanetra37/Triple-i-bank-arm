import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, fmt } from "../api";
import { useAuth } from "../auth";
import { Badge, ErrorBox, Modal, Tabs, Info } from "../components/ui";

export default function Library() {
  const { has } = useAuth();
  const qc = useQueryClient();
  const versions = useQuery({ queryKey: ["libs"], queryFn: () => api<any[]>("/library/versions") });
  const [vid, setVid] = useState("");
  useEffect(() => { if (!vid && versions.data?.length) setVid(versions.data[0].id); }, [versions.data, vid]);
  const d = useQuery({ queryKey: ["lib", vid], queryFn: () => api(`/library/versions/${vid}`), enabled: !!vid });
  const [tab, setTab] = useState("topics");
  const [newDraft, setNewDraft] = useState(false);
  const [publish, setPublish] = useState(false);
  const edit = has("library_admin");
  const v = d.data?.version;
  const draft = v?.status === "Draft";
  const inv = () => { qc.invalidateQueries({ queryKey: ["lib", vid] }); qc.invalidateQueries({ queryKey: ["libs"] }); };
  return (
    <>
      <div className="topbar">
        <div><h1>Library <Info term="library" /></h1><p className="muted">Fixed content shared by all banks: topics, requirements, method parameters, request list and peers. Versions go Draft → Published → Retired; published versions are read-only and every engagement is pinned to one.</p></div>
        <div className="row">
          <select value={vid} onChange={(e) => setVid(e.target.value)} style={{ width: 220 }}>{(versions.data || []).map((x) => <option key={x.id} value={x.id}>{x.code} ({x.status})</option>)}</select>
          {edit && <button onClick={() => setNewDraft(true)}>New draft from this version</button>}
          {edit && draft && <button className="primary" onClick={() => setPublish(true)}>Publish</button>}
        </div>
      </div>
      {v && <p className="small muted">Status <Badge v={v.status} cls="x" /> · published {fmt.d(v.published_at)} · {v.change_notes}</p>}
      {d.data?.parameter_problems?.length > 0 && <div className="alert err">{d.data.parameter_problems.join("; ")} (Q02)</div>}
      <Tabs value={tab} onChange={setTab} tabs={[["topics", `Topics (${d.data?.topics.length ?? 0})`], ["params", "Method parameters"], ["requests", "Standard request list"], ["peers", "Peers"], ["reqs", "Requirements"]]} />
      {tab === "topics" && d.data && (
        <div className="tablewrap"><table><thead><tr><th>Code</th><th>Name</th><th>Theme</th><th>Preset role</th><th>IFRS S2</th><th className="num">Disclosures</th></tr></thead>
          <tbody>{d.data.topics.map((t: any) => <tr key={t.id}><td>{t.code}</td><td>{t.name}</td><td>{t.theme}</td><td>{t.preset_role || "–"}</td><td>{t.s2_relevant ? "✓" : ""}</td><td className="num">{t.disclosure_count}</td></tr>)}</tbody></table></div>
      )}
      {tab === "params" && d.data && <Params v={v} editable={edit && draft} onSaved={inv} />}
      {tab === "requests" && d.data && (
        <table><thead><tr><th>Code</th><th>Title</th><th>Purpose</th><th>Priority</th></tr></thead>
          <tbody>{d.data.request_templates.map((r: any) => <tr key={r.id}><td>{r.code}</td><td>{r.title}</td><td className="small">{r.purpose}</td><td>{r.priority}</td></tr>)}</tbody></table>
      )}
      {tab === "peers" && d.data && (
        <table><thead><tr><th>Peer</th><th>Country</th><th>Report year</th><th>Report</th><th className="num">Topics scored</th></tr></thead>
          <tbody>{d.data.peers.map((p: any) => <tr key={p.id}><td>{p.name}</td><td>{p.country}</td><td>{p.report_year}</td><td className="small">{p.report_title}</td><td className="num">{d.data.peer_scores.filter((s: any) => s.peer_id === p.id).length}</td></tr>)}</tbody></table>
      )}
      {tab === "reqs" && vid && <Reqs vid={vid} counts={d.data?.requirement_counts_by_standard || {}} />}
      {newDraft && <NewDraft from={vid} onClose={() => setNewDraft(false)} onDone={(id: string) => { setNewDraft(false); inv(); setVid(id); }} />}
      {publish && <PublishModal vid={vid} onClose={() => setPublish(false)} onDone={() => { setPublish(false); inv(); }} />}
    </>
  );
}

function Reqs({ vid, counts }: any) {
  const q = useQuery({ queryKey: ["reqs", vid], queryFn: () => api<any[]>(`/library/versions/${vid}/requirements`) });
  return (
    <>
      <p className="small muted">Counts by standard: {Object.entries(counts).map(([k, v]) => `${k} ${v}`).join(" · ") || "–"}</p>
      <table><thead><tr><th>Code</th><th>Standard</th><th>Paragraph</th><th>Text</th><th>Topic</th></tr></thead>
        <tbody>{(q.data || []).map((r) => <tr key={r.id}><td>{r.code}</td><td>{r.standard}</td><td>{r.paragraph}</td><td className="small">{r.text}</td><td>{r.topic_code}</td></tr>)}</tbody></table>
    </>
  );
}

function Params({ v, editable, onSaved }: any) {
  const [text, setText] = useState(JSON.stringify(v.parameters, null, 2));
  const m = useMutation({ mutationFn: () => api(`/library/versions/${v.id}/parameters`, { method: "PUT", body: { parameters: JSON.parse(text), row_version: v.row_version } }), onSuccess: onSaved });
  const p = v.parameters;
  return (
    <div className="grid g2">
      <div className="card">
        <h3>Likelihood weights</h3>
        <table><thead><tr><th>Factor</th><th className="num">Risk</th><th className="num">Opportunity</th></tr></thead>
          <tbody>{Object.keys(p.likelihood_weights.risk).map((k) => <tr key={k}><td>{k}</td><td className="num">{(p.likelihood_weights.risk[k] * 100).toFixed(0)}%</td><td className="num">{(p.likelihood_weights.opportunity[k] * 100).toFixed(0)}%</td></tr>)}</tbody></table>
        <h3>Magnitude weights</h3>
        <table><tbody>{Object.entries(p.magnitude_weights).map(([k, w]: any) => <tr key={k}><td>{k}</td><td className="num">{(w * 100).toFixed(0)}%</td></tr>)}</tbody></table>
        <h3>Thresholds</h3>
        <table><tbody>{Object.entries(p.thresholds).map(([k, w]: any) => <tr key={k}><td>{k.replace(/_/g, " ")}</td><td className="num">{w}</td></tr>)}</tbody></table>
      </div>
      <div className="card">
        <h3>Edit parameters (JSON){!editable && " · read-only"}</h3>
        {!editable && <p className="small muted">Published versions cannot change. Create a new draft to edit the parameters.</p>}
        <ErrorBox error={m.error} />
        <textarea style={{ minHeight: 420, fontFamily: "ui-monospace, monospace", fontSize: 12 }} value={text} disabled={!editable} onChange={(e) => setText(e.target.value)} />
        {editable && <button className="primary" onClick={() => m.mutate()}>Save parameters</button>}
      </div>
    </div>
  );
}

function NewDraft({ from, onClose, onDone }: any) {
  const [code, setCode] = useState("");
  const m = useMutation({ mutationFn: () => api("/library/versions", { body: { code, from_version_id: from } }), onSuccess: (r: any) => onDone(r.id) });
  return <Modal title="New draft library version" onClose={onClose}><ErrorBox error={m.error} />
    <div className="field"><label>Version code</label><input value={code} onChange={(e) => setCode(e.target.value)} placeholder="2026.2" /></div>
    <button className="primary" disabled={!code} onClick={() => m.mutate()}>Create draft</button></Modal>;
}

function PublishModal({ vid, onClose, onDone }: any) {
  const [notes, setNotes] = useState("");
  const m = useMutation({ mutationFn: () => api(`/library/versions/${vid}/publish`, { body: { change_notes: notes } }), onSuccess: onDone });
  return <Modal title="Publish library version" onClose={onClose}><ErrorBox error={m.error} />
    <p className="small muted">Published versions are read-only. Change notes are required and shown to every bank pinned to this version.</p>
    <div className="field"><label>Change notes</label><textarea value={notes} onChange={(e) => setNotes(e.target.value)} /></div>
    <button className="primary" disabled={!notes.trim()} onClick={() => m.mutate()}>Publish</button></Modal>;
}
