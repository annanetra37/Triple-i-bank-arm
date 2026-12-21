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
      <Tabs value={tab} onChange={setTab} tabs={[["topics", `Topics (${d.data?.topics.length ?? 0})`], ["params", "Method parameters"], ["requests", "Standard request list"], ["peers", "Peers"], ["reqs", "Requirements"], ["diff", "Compare versions"]]} />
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
      {tab === "diff" && vid && <LibDiff vid={vid} versions={versions.data || []} />}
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

const sh = (v: any) => (v === null || v === undefined || v === "" ? "–" : typeof v === "object" ? JSON.stringify(v) : String(v));

/** US-3.11: what changed between two library versions, to tell banks (e.g. new IFRS S2 amendments). */
function LibDiff({ vid, versions }: { vid: string; versions: any[] }) {
  const others = versions.filter((v) => v.id !== vid);
  const [base, setBase] = useState("");
  const b = base || others[0]?.id || "";
  const q = useQuery({ queryKey: ["libdiff", b, vid], queryFn: () => api<any>(`/library/versions/${b}/diff/${vid}`), enabled: !!b });
  if (!others.length) return <p className="muted">Only one library version exists, so there is nothing to compare yet.</p>;
  const d = q.data;
  const count = d ? d.topics.added.length + d.topics.removed.length + d.topics.changed.length + d.requirements.added.length
    + d.requirements.removed.length + d.requirements.changed.length + d.peers.added.length + d.peers.removed.length
    + d.peers.changed.length + d.parameters.length : 0;
  return (
    <div className="card">
      <div className="row"><span>Changes in the selected version compared with</span>
        <select value={b} onChange={(e) => setBase(e.target.value)} style={{ width: 240 }}>{others.map((v) => <option key={v.id} value={v.id}>{v.code} ({v.status})</option>)}</select></div>
      <ErrorBox error={q.error} />
      {d && (count === 0 ? <p className="muted">No differences.</p> : (
        <>
          <p className="small muted">{count} change(s) from {d.a.code} to {d.b.code}.{d.b.change_notes ? ` Change notes: ${d.b.change_notes}` : ""}</p>
          {(d.topics.added.length + d.topics.removed.length + d.topics.changed.length) > 0 && <><h3>Topics</h3><ul className="small">
            {d.topics.added.map((t: any) => <li key={"a" + t.code}><span className="badge b-done">added</span> {t.code} {t.name}</li>)}
            {d.topics.removed.map((t: any) => <li key={"r" + t.code}><span className="badge b-error">removed</span> {t.code} {t.name}</li>)}
            {d.topics.changed.map((t: any) => <li key={"c" + t.code}><b>{t.code}</b>: {t.changes.map((c: any) => `${c.field} ${sh(c.before)} → ${sh(c.after)}`).join("; ")}</li>)}</ul></>}
          {(d.requirements.added.length + d.requirements.removed.length + d.requirements.changed.length) > 0 && <><h3>Requirements</h3><ul className="small">
            {d.requirements.added.map((r: any) => <li key={"a" + r.code}><span className="badge b-done">added</span> {r.code} · {r.standard} {r.paragraph}{r.topic ? ` (topic ${r.topic})` : ""}</li>)}
            {d.requirements.removed.map((r: any) => <li key={"r" + r.code}><span className="badge b-error">removed</span> {r.code} · {r.standard} {r.paragraph}</li>)}
            {d.requirements.changed.map((r: any) => <li key={"c" + r.code}><b>{r.code}</b>: {r.changes.map((c: any) => `${c.field} changed`).join("; ")}</li>)}</ul></>}
          {(d.peers.added.length + d.peers.removed.length + d.peers.changed.length) > 0 && <><h3>Peers</h3><ul className="small">
            {d.peers.added.map((p: string) => <li key={"a" + p}><span className="badge b-done">added</span> {p}</li>)}
            {d.peers.removed.map((p: string) => <li key={"r" + p}><span className="badge b-error">removed</span> {p}</li>)}
            {d.peers.changed.map((p: any) => <li key={"c" + p.name}><b>{p.name}</b>: {p.scores.map((x: any) => `${x.topic} ${sh(x.before)} → ${sh(x.after)}`).join("; ")}{p.report_year[0] !== p.report_year[1] ? ` · report year ${p.report_year[0]} → ${p.report_year[1]}` : ""}</li>)}</ul></>}
          {d.parameters.length > 0 && <><h3>Method parameters</h3><table><thead><tr><th>Parameter</th><th>Before</th><th>After</th></tr></thead>
            <tbody>{d.parameters.map((p: any) => <tr key={p.key}><td><code>{p.key}</code></td><td>{sh(p.before)}</td><td>{sh(p.after)}</td></tr>)}</tbody></table></>}
        </>
      ))}
    </div>
  );
}
