import { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";
import { useEngagement } from "../hooks";
import { Citations } from "../components/Citations";
import { History } from "../components/History";
import { Badge, Drawer, ErrorBox, Info, Tabs } from "../components/ui";

const SIGNAL_HELP: Record<string, string> = {
  s1: "S1 – Strategy and plans mention the topic (0 none · 1 mention · 2 specific actions/targets)",
  s2: "S2 – Risk management covers it (0 none · 1 general · 2 specific process/limits)",
  s3: "S3 – Portfolio or operations exposure evidence (0 none · 1 qualitative · 2 quantified)",
  s4: "S4 – Governance attention: board/committee (0 none · 1 occasional · 2 regular)",
  s5: "S5 – Stakeholder or regulator pressure (0 none · 1 indirect · 2 direct)",
};

export default function Topics() {
  const { eid, approved } = useEngagement();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["topics", eid], queryFn: () => api(`/engagements/${eid}/topics`) });
  const [params, setParams] = useSearchParams();
  const layer = ["l1", "l2", "l3"].includes(params.get("tab") || "") ? params.get("tab")! : "l1";
  const setLayer = (v: string) => setParams({ tab: v }, { replace: true });
  const [filter, setFilter] = useState("");
  const [sel, setSel] = useState<string | null>(null);
  const topics: any[] = q.data?.topics || [];
  const shown = useMemo(() => topics.filter((t) => {
    if (filter && !`${t.code} ${t.name} ${t.theme}`.toLowerCase().includes(filter.toLowerCase())) return false;
    if (layer === "l2") return ["Pass", "Pass - conditional"].includes(t.l1_result);
    return true;
  }), [topics, filter, layer]);
  const count = (f: (t: any) => boolean) => topics.filter(f).length;
  const current = topics.find((t) => t.id === sel);
  return (
    <>
      <h1>Materiality screening: Layers 1–3</h1>
      <p className="muted">Layer 1 screens the topic universe against the bank's value chain; Layer 2 scores the bank's own evidence (S1–S5); Layer 3 benchmarks against peers and sets the final role.</p>
      <div className="grid g4">
        <div className="kpi"><div className="v">{topics.length}</div><div className="l">Universe topics <Info term="universe" /></div></div>
        <div className="kpi"><div className="v">{count((t) => ["Pass", "Pass - conditional"].includes(t.l1_result))}</div><div className="l">Going to Layer 2 <Info term="layer1" /></div></div>
        <div className="kpi"><div className="v">{count((t) => t.verdict === "Keep")} / {count((t) => t.verdict === "Tentative")}</div><div className="l">Keep / Tentative <Info term="verdict" /></div></div>
        <div className="kpi"><div className="v">{count((t) => t.layer3.final_role === "Lead")}</div><div className="l">Lead topics after Layer 3 <Info term="role" /></div></div>
      </div>
      <div className="row" style={{ margin: "14px 0" }}>
        <Tabs value={layer} onChange={setLayer} tabs={[["l1", "Layer 1 · value chain"], ["l2", "Layer 2 · bank evidence"], ["l3", "Layer 3 · peers and role"]]} />
        <input style={{ width: 260, marginLeft: "auto" }} placeholder="Filter topics…" value={filter} onChange={(e) => setFilter(e.target.value)} />
      </div>
      <ErrorBox error={q.error} />
      <div className="tablewrap">
        <table>
          <thead>
            {layer === "l1" && <tr><th>Code</th><th>Topic</th><th>Theme</th><th>Layer 1 result</th><th>Nodes</th><th>Risk channel</th><th>Horizon</th></tr>}
            {layer === "l2" && <tr><th>Code</th><th>Topic</th>{["s1", "s2", "s3", "s4", "s5"].map((s) => <th key={s} className="num" title={SIGNAL_HELP[s]}>{s.toUpperCase()}</th>)}<th className="num">Total</th><th>Strength</th><th>Suggested</th><th>Verdict</th></tr>}
            {layer === "l3" && <tr><th>Code</th><th>Topic</th><th>Verdict</th><th className="num">Peers at 2</th><th className="num">Peers ≥1</th><th>Outcome</th><th>Final role</th></tr>}
          </thead>
          <tbody>
            {shown.map((t) => (
              <tr key={t.id} className="click" onClick={() => setSel(t.id)}>
                <td>{t.code}</td><td>{t.name}{t.preset_role && <span className="badge" style={{ marginLeft: 6 }}>{t.preset_role} preset</span>}</td>
                {layer === "l1" && <><td>{t.theme}</td><td><Badge v={t.l1_result} cls="x" /></td><td className="small">{t.l1_nodes || "–"}</td><td className="small">{t.l1_risk_channel || "–"}</td><td>{t.l1_horizon || "–"}</td></>}
                {layer === "l2" && <>{["s1", "s2", "s3", "s4", "s5"].map((s) => <td key={s} className="num">{t.layer2.signals[s]}{t.critical_rule_applied && t.critical_signal === s ? "*" : ""}</td>)}
                  <td className="num">{t.layer2.total}</td><td><Badge v={t.layer2.strength} />{t.critical_rule_applied && <span className="badge b-crit" style={{ marginLeft: 4 }}>critical rule</span>}</td><td>{t.suggested_verdict}</td>
                  <td>{t.verdict ? <Badge v={t.verdict} cls={t.verdict === t.suggested_verdict ? "x" : "warning"} /> : "–"}</td></>}
                {layer === "l3" && <><td>{t.verdict || "–"}</td><td className="num">{t.layer3.peers_at_2}</td><td className="num">{t.layer3.peers_ge_1}</td><td>{t.layer3.outcome}</td>
                  <td><Badge v={t.layer3.final_role} cls="x" />{t.layer3.overridden && <span className="badge b-warning" style={{ marginLeft: 4 }}>override</span>}</td></>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {current && <TopicDrawer initialTab={layer} eid={eid} t={current} options={q.data.options} approved={approved} onClose={() => setSel(null)}
        onSaved={() => qc.invalidateQueries({ queryKey: ["topics", eid] })} />}
    </>
  );
}

function TopicDrawer({ initialTab, eid, t, options, approved, onClose, onSaved }: any) {
  const [tab, setTab] = useState(initialTab || "l1");
  const [f, setF] = useState<any>({});
  const save = useMutation({
    mutationFn: (body: any) => api(`/assessments/${t.id}`, { method: "PATCH", body: { ...body, row_version: t.row_version } }),
    onSuccess: () => { setF({}); onSaved(); },
  });
  const v = (k: string) => (k in f ? f[k] : t[k]);
  const set = (k: string, val: any) => setF({ ...f, [k]: val });
  const ro4 = approved(4), ro5 = approved(5), ro6 = approved(6);
  return (
    <Drawer title={`${t.code} · ${t.name}`} onClose={onClose}>
      <p className="muted small">{t.theme}{t.description ? ` · ${t.description}` : ""}{t.s2_relevant ? " · IFRS S2 relevant" : ""}</p>
      <Tabs value={tab} onChange={setTab} tabs={[["l1", "Layer 1"], ["l2", "Layer 2"], ["l3", "Layer 3"], ["history", "History"]]} />
      <ErrorBox error={save.error} />
      {tab === "l1" && (
        <>
          {t.preset_role && <div className="alert info">This topic is preset as <b>{t.preset_role}</b> by the library and is locked.</div>}
          {ro4 && <div className="alert info">Step 4 is approved: read-only.</div>}
          <div className="grid g2">
            <div className="field"><label>Result <Info term="layer1" /></label>
              <select disabled={!!t.preset_role || ro4} value={v("l1_result") || ""} onChange={(e) => set("l1_result", e.target.value || null)}>
                <option value="">Not screened</option>{options.l1_results.filter((r: string) => t.preset_role || !["Enabler", "Core"].includes(r)).map((r: string) => <option key={r}>{r}</option>)}
              </select></div>
            <div className="field"><label>Horizon <Info term="horizon" /></label>
              <select disabled={ro4} value={v("l1_horizon") || ""} onChange={(e) => set("l1_horizon", e.target.value || null)}>
                <option value="">–</option>{["Short", "Medium", "Long"].map((h) => <option key={h}>{h}</option>)}</select></div>
          </div>
          <div className="field"><label>Value-chain nodes (U1–U8 upstream, C1–C10 core, D1–D11 downstream) <Info term="nodes" /></label><input disabled={ro4} value={v("l1_nodes") || ""} onChange={(e) => set("l1_nodes", e.target.value)} /></div>
          <div className="grid g2">
            <div className="field"><label>Risk channel</label><input disabled={ro4} value={v("l1_risk_channel") || ""} onChange={(e) => set("l1_risk_channel", e.target.value)} /></div>
            <div className="field"><label>Opportunity channel</label><input disabled={ro4} value={v("l1_opportunity_channel") || ""} onChange={(e) => set("l1_opportunity_channel", e.target.value)} /></div>
          </div>
          <div className="field"><label>Rationale {v("l1_result") === "Filter out" && "(required for Filter out)"}</label><textarea disabled={ro4} value={v("l1_rationale") || ""} onChange={(e) => set("l1_rationale", e.target.value)} /></div>
          <button className="primary" disabled={ro4 || !Object.keys(f).length} onClick={() => save.mutate(f)}>Save Layer 1</button>
        </>
      )}
      {tab === "l2" && (
        <>
          {ro5 && <div className="alert info">Step 5 is approved: read-only.</div>}
          <p className="small muted">Score each signal 0/1/2. A score above 0 needs a citation first. Strong = total ≥ 7 with at least three 2s; Moderate = total ≥ 5; Weak otherwise.</p>
          {["s1", "s2", "s3", "s4", "s5"].map((s) => (
            <div key={s} className="card" style={{ padding: 10, marginBottom: 8 }}>
              <div className="row" style={{ justifyContent: "space-between" }}>
                <b>{s.toUpperCase()} <Info term="layer2" text={SIGNAL_HELP[s]} label={`Signal ${s.toUpperCase()}`} /></b>
                <div className="row sigpick">{[0, 1, 2].map((n) => <button key={n} disabled={ro5} className={t[s] === n ? "on" : ""} onClick={() => save.mutate({ [s]: n })}>{n}</button>)}</div>
              </div>
              <div className="small muted" style={{ margin: "4px 0" }}>{SIGNAL_HELP[s]}</div>
              <Citations eid={eid} objectType="topic_assessment" objectId={t.id} field={s} readOnly={ro5} />
            </div>
          ))}
          <p>Total <b>{t.layer2.total}</b> · strength <Badge v={t.layer2.strength} /> <Info term="strength" /> · suggested verdict <b>{t.suggested_verdict}</b></p>
          <h3>Critical-topic rule <Info term="critical" /></h3>
          <div className="grid g2">
            <div className="field"><label>Apply rule</label><select disabled={ro5} value={v("critical_rule_applied") ? "yes" : "no"} onChange={(e) => set("critical_rule_applied", e.target.value === "yes")}><option value="no">No</option><option value="yes">Yes</option></select></div>
            <div className="field"><label>Signal lifted 0 → 1</label><select disabled={ro5} value={v("critical_signal") || ""} onChange={(e) => set("critical_signal", e.target.value || null)}><option value="">–</option>{["s1", "s2", "s3", "s4", "s5"].map((s) => <option key={s} value={s}>{s.toUpperCase()}</option>)}</select></div>
          </div>
          <div className="field"><label>Reason for the critical rule</label><textarea disabled={ro5} value={v("critical_reason") || ""} onChange={(e) => set("critical_reason", e.target.value)} /></div>
          <h3>Verdict <Info term="verdict" /></h3>
          <div className="grid g2">
            <div className="field"><label>Verdict (suggested: {t.suggested_verdict})</label><select disabled={ro5} value={v("verdict") || ""} onChange={(e) => set("verdict", e.target.value || null)}><option value="">–</option>{options.verdicts.map((x: string) => <option key={x}>{x}</option>)}</select></div>
            <div className="field"><label>Merge into (topic or candidate code)</label><input disabled={ro5} value={v("merge_target_code") || ""} onChange={(e) => set("merge_target_code", e.target.value)} /></div>
          </div>
          <button className="primary" disabled={ro5 || !Object.keys(f).length} onClick={() => save.mutate(f)}>Save Layer 2</button>
        </>
      )}
      {tab === "l3" && (
        <>
          <p>Peers at 2: <b>{t.layer3.peers_at_2}</b> · peers at ≥1: <b>{t.layer3.peers_ge_1}</b> · outcome <b>{t.layer3.outcome}</b> · computed role <Badge v={t.layer3.computed_role} cls="x" /> · final role <Badge v={t.layer3.final_role} cls="x" /> <Info term="layer3" /></p>
          <p className="small muted">The outcome and role are set by the rules. An override needs a reason code (R1–R6) and text.</p>
          <div className="grid g2">
            <div className="field"><label>Override role</label><select disabled={ro6} value={v("l3_override_role") || ""} onChange={(e) => set("l3_override_role", e.target.value || null)}><option value="">No override</option>{options.final_roles.map((x: string) => <option key={x}>{x}</option>)}</select></div>
            <div className="field"><label>Reason code</label><select disabled={ro6} value={v("l3_override_reason_code") || ""} onChange={(e) => set("l3_override_reason_code", e.target.value || null)}><option value="">–</option>{Object.entries(options.grouping_rules).map(([k, d]: any) => <option key={k} value={k}>{k} – {d}</option>)}</select></div>
          </div>
          <div className="field"><label>Override text</label><textarea disabled={ro6} value={v("l3_override_text") || ""} onChange={(e) => set("l3_override_text", e.target.value)} /></div>
          <button className="primary" disabled={ro6 || !Object.keys(f).length} onClick={() => save.mutate(f)}>Save Layer 3</button>
        </>
      )}
      {tab === "history" && <History objectId={t.id} />}
    </Drawer>
  );
}
