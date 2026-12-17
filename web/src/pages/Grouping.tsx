import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";
import { useEngagement } from "../hooks";
import { History } from "../components/History";
import { Badge, Drawer, ErrorBox, Modal, Info } from "../components/ui";

export default function Grouping() {
  const { eid, approved } = useEngagement();
  const qc = useQueryClient();
  const cands = useQuery({ queryKey: ["candidates", eid], queryFn: () => api<any[]>(`/engagements/${eid}/candidates`) });
  const topics = useQuery({ queryKey: ["topics", eid], queryFn: () => api(`/engagements/${eid}/topics`) });
  const [adding, setAdding] = useState(false);
  const [sel, setSel] = useState<any>(null);
  const ro = approved(7);
  const inv = () => { qc.invalidateQueries({ queryKey: ["candidates", eid] }); qc.invalidateQueries({ queryKey: ["topics", eid] }); qc.invalidateQueries({ queryKey: ["rows", eid] }); };
  const assign = useMutation({
    mutationFn: ({ aid, candidate_id, is_lead }: any) => api(`/assessments/${aid}`, { method: "PATCH", body: { candidate_id, is_lead } }),
    onSuccess: inv,
  });
  const all: any[] = topics.data?.topics || [];
  const leads = all.filter((t) => t.layer3.final_role === "Lead");
  const subs = all.filter((t) => t.layer3.final_role === "Sub-topic");
  const rules = topics.data?.options?.grouping_rules || {};
  return (
    <>
      <div className="topbar">
        <div><h1>Grouping: candidates and scoring rows</h1>
          <p className="muted">Put every lead topic into exactly one candidate (T01…), citing a grouping rule R1–R6. A candidate marked Both gets one risk row and one opportunity row: risks and opportunities are never netted.</p></div>
        <button className="primary" disabled={ro} onClick={() => setAdding(true)}>New candidate</button>
      </div>
      <ErrorBox error={assign.error || cands.error} />
      <div className="grid g2">
        <div className="card">
          <h3>Lead topics ({leads.length}) <Info term="role" /></h3>
          <table><thead><tr><th>Topic</th><th>Outcome</th><th>Candidate</th></tr></thead>
            <tbody>{leads.map((t) => (
              <tr key={t.id}><td>{t.code} <span className="small muted">{t.name}</span></td><td className="small">{t.layer3.outcome}</td>
                <td><select disabled={ro} value={t.candidate_id || ""} onChange={(e) => assign.mutate({ aid: t.id, candidate_id: e.target.value || null, is_lead: !!e.target.value })}>
                  <option value="">– none (Q04) –</option>{(cands.data || []).map((c) => <option key={c.id} value={c.id}>{c.code} {c.name}</option>)}</select></td></tr>
            ))}</tbody></table>
          {subs.length > 0 && <><h3>Sub-topics ({subs.length})</h3><p className="small muted">Sub-topics follow their lead / merge target automatically: {subs.map((s) => `${s.code} → ${s.merge_target_code || "?"}`).join(", ")}</p></>}
        </div>
        <div>
          {(cands.data || []).map((c) => (
            <div key={c.id} className="card" style={{ cursor: "pointer" }} onClick={() => setSel(c)}>
              <div className="row" style={{ justifyContent: "space-between" }}>
                <b>{c.code} · {c.name}</b><Badge v={c.side} cls="x" />
              </div>
              <div className="small muted">Rule {c.rule_code || "–"}{c.rule_code && rules[c.rule_code] ? ` (${rules[c.rule_code]})` : ""}{c.kept_apart_note ? ` · kept apart from: ${c.kept_apart_note}` : ""}</div>
              <div className="small">Topics: {c.topics.map((t: any) => t.code + (t.is_lead ? " (lead)" : "")).join(", ") || <span style={{ color: "var(--high)" }}>no lead topic (Q04)</span>}</div>
            </div>
          ))}
        </div>
      </div>
      {adding && <CandidateForm eid={eid} rules={rules} onClose={() => setAdding(false)} onDone={() => { setAdding(false); inv(); }} />}
      {sel && <Drawer title={`${sel.code} · ${sel.name}`} onClose={() => setSel(null)}>
        <CandidateForm eid={eid} rules={rules} existing={sel} onClose={() => setSel(null)} onDone={() => { setSel(null); inv(); }} inline />
        <h3>History</h3><History objectId={sel.id} />
      </Drawer>}
    </>
  );
}

function CandidateForm({ eid, rules, existing, onClose, onDone, inline }: any) {
  const [f, setF] = useState<any>(existing ? { name: existing.name, side: existing.side, rule_code: existing.rule_code, kept_apart_note: existing.kept_apart_note } : { side: "Risk" });
  const m = useMutation({
    mutationFn: () => existing ? api(`/candidates/${existing.id}`, { method: "PATCH", body: { ...f, row_version: existing.row_version } }) : api(`/engagements/${eid}/candidates`, { body: f }),
    onSuccess: onDone,
  });
  const body = (
    <>
      <ErrorBox error={m.error} />
      <div className="field"><label>Name</label><input value={f.name || ""} onChange={(e) => setF({ ...f, name: e.target.value })} /></div>
      <div className="grid g2">
        <div className="field"><label>Side <Info term="row" /></label><select value={f.side} onChange={(e) => setF({ ...f, side: e.target.value })}>{["Risk", "Opportunity", "Both"].map((s) => <option key={s}>{s}</option>)}</select></div>
        <div className="field"><label>Grouping rule <Info term="candidate" /></label><select value={f.rule_code || ""} onChange={(e) => setF({ ...f, rule_code: e.target.value || null })}><option value="">–</option>{Object.entries(rules).map(([k, d]: any) => <option key={k} value={k}>{k} – {d}</option>)}</select></div>
      </div>
      <div className="field"><label>Kept apart from (note)</label><input value={f.kept_apart_note || ""} onChange={(e) => setF({ ...f, kept_apart_note: e.target.value })} /></div>
      <button className="primary" disabled={!f.name} onClick={() => m.mutate()}>{existing ? "Save" : "Create"}</button>
    </>
  );
  return inline ? body : <Modal title="New candidate" onClose={onClose}>{body}</Modal>;
}
