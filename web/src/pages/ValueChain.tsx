import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";
import { useEngagement } from "../hooks";
import { Citations } from "../components/Citations";
import { Drawer, ErrorBox, Info } from "../components/ui";

const STAGE_HELP: Record<string, string> = {
  Upstream: "Who the bank depends on: funders, suppliers, networks.",
  Core: "The bank itself: governance, risk, lending, operations, people.",
  Downstream: "Who the bank serves and finances: borrowers, depositors, communities.",
};

/** US-7.1: the standard value-chain template (U1–U8, C1–C10, D1–D11) with bank facts and citations. */
export default function ValueChain() {
  const { eid, approved } = useEngagement();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["value-chain", eid], queryFn: () => api<any>(`/engagements/${eid}/value-chain`) });
  const [sel, setSel] = useState<string | null>(null);
  const ro = approved(3);
  if (!q.data) return <p className="muted">Loading…</p>;
  const nodes: any[] = q.data.nodes;
  const current = nodes.find((n) => n.id === sel);
  const filled = nodes.filter((n) => n.facts?.trim() || !n.applicable).length;
  return (
    <>
      <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
        <div>
          <h1>Value chain <Info term="nodes" /></h1>
          <p className="muted">The same 29 nodes for every bank. For each node, note the bank's facts and cite where they come from. The number on each node is how many topics passing Layer 1 touch it.</p>
        </div>
        <div className="card" style={{ padding: "10px 14px", minWidth: 170 }}><b>{filled} / {nodes.length}</b><div className="small muted">nodes described</div></div>
      </div>
      {q.data.passing_without_nodes.length > 0 && (
        <div className="alert warn">{q.data.passing_without_nodes.length} topic(s) pass Layer 1 without any node: {q.data.passing_without_nodes.slice(0, 8).map((t: any) => t.code).join(", ")}{q.data.passing_without_nodes.length > 8 ? "…" : ""}. Add their nodes in <Link to={`/e/${eid}/topics?tab=l1`}>Screening → Layer 1</Link>.</div>
      )}
      <div className="vc-grid">
        {q.data.stages.map((stage: string) => (
          <section key={stage} className={`vc-col vc-${stage.toLowerCase()}`} aria-label={stage}>
            <h2>{stage}</h2>
            <p className="small muted">{STAGE_HELP[stage]}</p>
            {nodes.filter((n) => n.stage === stage).map((n) => (
              <button key={n.id} className={`vc-node${n.applicable ? "" : " na"}${n.facts?.trim() ? " has-facts" : ""}`} onClick={() => setSel(n.id)}>
                <span className="vc-code">{n.code}</span>
                <span className="vc-name">{n.name}</span>
                <span className="vc-count" title="Topics passing Layer 1 that touch this node">{n.applicable ? n.passing_count : "n/a"}</span>
              </button>
            ))}
          </section>
        ))}
      </div>
      {current && <NodeDrawer eid={eid} node={current} ro={ro} onClose={() => setSel(null)} onSaved={() => qc.invalidateQueries({ queryKey: ["value-chain", eid] })} />}
    </>
  );
}

function NodeDrawer({ eid, node, ro, onClose, onSaved }: any) {
  const [facts, setFacts] = useState(node.facts || "");
  const [applicable, setApplicable] = useState(node.applicable);
  const save = useMutation({
    mutationFn: () => api(`/value-chain-nodes/${node.id}`, { method: "PATCH", body: { facts, applicable, row_version: node.row_version } }),
    onSuccess: onSaved,
  });
  return (
    <Drawer title={`${node.code} · ${node.name}`} onClose={onClose}>
      <p className="muted small">{node.stage} · {STAGE_HELP[node.stage]}</p>
      {ro && <div className="alert info">Step 3 is approved: read-only.</div>}
      <ErrorBox error={save.error} />
      {save.isSuccess && <div className="alert ok">Saved.</div>}
      <div className="field"><label><input type="checkbox" checked={applicable} disabled={ro} onChange={(e) => setApplicable(e.target.checked)} /> This node applies to the bank</label></div>
      <div className="field"><label htmlFor="facts">Bank facts for this node</label>
        <textarea id="facts" rows={5} disabled={ro} value={facts} onChange={(e) => setFacts(e.target.value)} placeholder="e.g. 38% of loans go to SMEs, mainly trade and agriculture (loan book v1)" /></div>
      <button className="primary" disabled={ro || save.isPending} onClick={() => save.mutate()}>Save</button>
      <h3 style={{ marginTop: 18 }}>Sources</h3>
      <Citations eid={eid} objectType="value_chain_node" objectId={node.id} field="facts" readOnly={ro} />
      <h3 style={{ marginTop: 18 }}>Topics touching {node.code} ({node.topic_count})</h3>
      {node.topics.length === 0 ? <p className="small muted">No topic lists this node yet. Add nodes to topics in Screening → Layer 1.</p> : (
        <table><thead><tr><th>Topic</th><th>Layer 1</th></tr></thead>
          <tbody>{node.topics.map((t: any) => <tr key={t.code}><td><Link to={`/e/${eid}/topics?tab=l1`}>{t.code}</Link> {t.name}</td><td>{t.result || "–"}</td></tr>)}</tbody></table>
      )}
    </Drawer>
  );
}
