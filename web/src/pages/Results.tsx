import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, download, fmt } from "../api";
import { useAuth } from "../auth";
import { useEngagement } from "../hooks";
import { Badge, Drawer, ErrorBox, Tabs, Info } from "../components/ui";

export default function Results() {
  const { eid, q: eng } = useEngagement();
  const { has } = useAuth();
  const qc = useQueryClient();
  const runs = useQuery({ queryKey: ["runs", eid], queryFn: () => api<any[]>(`/engagements/${eid}/runs`), refetchInterval: (q) => (q.state.data?.some((r: any) => r.status === "queued") ? 1500 : false) });
  const [params] = useSearchParams();
  const [runId, setRunId] = useState<string>(params.get("run") || "");
  useEffect(() => { if (runs.data?.length && !runs.data.some((r) => r.id === runId)) setRunId(runs.data[0].id); }, [runs.data, runId]);
  const run = useQuery({ queryKey: ["run", runId], queryFn: () => api(`/runs/${runId}`), enabled: !!runId && runs.data?.find((r) => r.id === runId)?.status === "done" });
  const start = useMutation({ mutationFn: () => api(`/engagements/${eid}/runs`, { method: "POST" }), onSuccess: (r: any) => { setRunId(r.id); qc.invalidateQueries({ queryKey: ["runs", eid] }); qc.invalidateQueries({ queryKey: ["dashboard", eid] }); } });
  const release = useMutation({ mutationFn: () => api(`/runs/${runId}/release`, { method: "POST" }), onSuccess: () => qc.invalidateQueries({ queryKey: ["runs", eid] }) });
  const workshop = useMutation({
    mutationFn: (on: boolean) => api<any>(`/engagements/${eid}/workshop`, { body: { on } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["engagement", eid] }),
  });
  const repro = useMutation({ mutationFn: () => api(`/runs/${runId}/reproduce`, { method: "POST" }) });
  const [tab, setTab] = useState("matrix");
  const [lineage, setLineage] = useState<string | null>(null);
  const [countOf, setCountOf] = useState<string | null>(null);
  const summary = runs.data?.find((r) => r.id === runId);
  const res = run.data?.results;
  return (
    <>
      <div className="topbar">
        <div><h1>Runs and results</h1><p className="muted">Results are never edited directly: change the inputs and run the engine again. Every run is frozen with its inputs, parameters and hashes.</p></div>
        <div className="row">
          {runs.data && runs.data.length > 0 && (
            <select value={runId} onChange={(e) => setRunId(e.target.value)} style={{ width: 260 }}>
              {runs.data.map((r) => <option key={r.id} value={r.id}>Run #{r.run_no} · {fmt.dt(r.created_at)}{r.released_at ? " · released" : ""}</option>)}
            </select>
          )}
          {has("consultant", "lead_reviewer") && <button className="primary" onClick={() => start.mutate()} disabled={start.isPending}>Run engine</button>}
        </div>
      </div>
      <ErrorBox error={start.error || release.error || run.error} />
      {summary && (
        <div className="card small">
          Run #{summary.run_no} · <Badge v={summary.status} /> · library {summary.library_version_code} · engine {summary.engine_version || "–"} ·
          input hash <code title={summary.input_hash}>{summary.input_hash?.slice(0, 12)}…</code> · result hash <code title={summary.result_hash}>{summary.result_hash?.slice(0, 12) || "–"}…</code> ·
          {summary.errors} errors, {summary.warnings} warnings · {summary.released_at ? `released ${fmt.dt(summary.released_at)}` : "not released to the bank"}
          <div className="row" style={{ marginTop: 6 }}>
            <button onClick={() => repro.mutate()}>Re-run snapshot (reproduce)</button>
            {has("consultant", "lead_reviewer") && summary.status === "done" && <button onClick={() => download(`/runs/${runId}/workshop-pack.xlsx`, "workshop-pack.xlsx")}>Download workshop pack</button>}
            {has("lead_reviewer") && <button onClick={() => workshop.mutate(!eng.data?.engagement?.workshop_mode)}>{eng.data?.engagement?.workshop_mode ? "End the workshop" : "Start the workshop"}</button>}
            {workshop.data?.message && <span className="small">{workshop.data.message}</span>}
            {has("lead_reviewer") && !summary.released_at && summary.status === "done" && <button onClick={() => release.mutate()}>Release this run to the bank</button>}
            {repro.data && <span className={`badge ${repro.data.identical ? "b-done" : "b-error"}`}>{repro.data.identical ? "Identical results reproduced" : "Results differ!"}</span>}
          </div>
          {summary.status === "failed" && <div className="alert err">{summary.error}</div>}
          {summary.status === "queued" && <div className="alert info">Running in the background…</div>}
        </div>
      )}
      {!runs.data?.length && <div className="alert info">No runs yet. Click “Run engine”.</div>}
      {res && (
        <>
          <div className="grid g4">
            {(["High", "Medium", "Low"] as const).map((k) => (
              <div key={k} className="kpi" style={{ cursor: "pointer" }} onClick={() => setCountOf(k)}><div className="v">{res.ratings[k]}</div><div className="l"><Badge v={k} /> rows · click for lineage {k === "High" && <Info term="lineage" />}</div></div>
            ))}
            <div className="kpi"><div className="v">{res.rows.filter((r: any) => r.provisional).length}</div><div className="l">Provisional rows <Info term="provisional" /></div></div>
          </div>
          <Tabs value={tab} onChange={setTab} tabs={[["matrix", "Materiality matrix"], ["list", "Final list"], ["funnel", "Funnel"], ["journey", "Topic journey"], ["l3", "Layer 3 in numbers"], ["compare", "Compare runs"], ["decisions", `Workshop decisions (${res.rows.filter((r: any) => r.rating === "Medium").length})`], ["checks", `Checks at run (${run.data.checks?.length || 0})`]]} />
          {tab === "matrix" && <Matrix rows={res.rows} onPick={setLineage} />}
          {tab === "list" && (
            <div className="tablewrap"><table>
              <thead><tr><th>Row</th><th>Candidate</th><th>Side</th><th className="num">L (chosen)</th><th className="num">M</th><th className="num">Score <Info term="score" /></th><th>Rating</th><th>Horizon</th><th>Material in <Info term="material_in" /></th><th>Distance to High <Info term="distance" /></th></tr></thead>
              <tbody>{[...res.rows].sort((a: any, b: any) => (b.score ?? 0) - (a.score ?? 0)).map((r: any) => (
                <tr key={r.row_id} className="click" onClick={() => setLineage(r.row_id)}>
                  <td><b>{r.code}</b>{r.provisional && <span className="badge b-warning" style={{ marginLeft: 4 }}>provisional</span>}</td><td>{r.name}</td><td>{r.side}</td>
                  <td className="num">{fmt.num(r.likelihood_chosen)}</td><td className="num">{fmt.num(r.magnitude)}</td><td className="num"><b>{fmt.num(r.score)}</b></td>
                  <td><Badge v={r.rating} /></td><td>{r.chosen_horizon}{r.horizon_overridden ? " (override)" : ""}</td><td>{r.material_in.join(", ") || "–"}</td><td className="small">{r.distance_to_high.join("; ") || "–"}</td>
                </tr>))}</tbody></table></div>
          )}
          {tab === "funnel" && (
            <div className="funnel">
              {[["universe", "Universe"], ["layer1_pass", "Pass Layer 1"], ["layer2_keep", "Keep (L2)"], ["layer2_tentative", "Tentative (L2)"], ["layer3_lead", "Lead after L3"], ["candidates", "Candidates"], ["rows", "Scoring rows"]].map(([k, l]) => (
                <div key={k} className="st" onClick={() => setTab(k === "rows" ? "list" : "journey")}><div className="v">{res.funnel[k]}</div><div className="l">{l}</div></div>
              ))}
            </div>
          )}
          {tab === "journey" && (
            <div className="tablewrap"><table><thead><tr><th>Topic</th><th>Name</th><th>End status</th></tr></thead>
              <tbody>{res.topic_journey.map((j: any) => <tr key={j.topic_id}><td>{j.code}</td><td>{res.topics.find((t: any) => t.topic_id === j.topic_id)?.name}</td><td>{j.status}</td></tr>)}</tbody></table></div>
          )}
          {tab === "l3" && (
            <table><thead><tr><th>Outcome</th><th className="num">Topics</th></tr></thead>
              <tbody>{Object.entries(res.layer3_in_numbers).map(([k, v]: any) => <tr key={k}><td>{k}</td><td className="num">{v}</td></tr>)}</tbody></table>
          )}
          {tab === "compare" && <Compare runId={runId} runs={(runs.data || []).filter((r: any) => r.status === "done")} />}
          {tab === "decisions" && <Decisions eid={eid} medium={res.rows.filter((r: any) => r.rating === "Medium")} />}
          {tab === "checks" && (
            <table><thead><tr><th>Code</th><th>Severity</th><th>Message</th></tr></thead>
              <tbody>{(run.data.checks || []).map((c: any, i: number) => <tr key={i}><td>{c.code}</td><td><Badge v={c.severity} /></td><td>{c.message}</td></tr>)}</tbody></table>
          )}
        </>
      )}
      {lineage && <Lineage runId={runId} rowId={lineage} onClose={() => setLineage(null)} />}
      {countOf && <CountLineage runId={runId} rating={countOf} onClose={() => setCountOf(null)} onPick={(id: string) => { setCountOf(null); setLineage(id); }} />}
    </>
  );
}

/* Materiality matrix: x = magnitude, y = likelihood at chosen horizon; curves L×M = 12 and 8. */
function Matrix({ rows, onPick }: { rows: any[]; onPick: (id: string) => void }) {
  const W = 640, H = 480, P = 48;
  const x = (m: number) => P + ((m - 1) / 4) * (W - 2 * P);
  const y = (l: number) => H - P - ((l - 1) / 4) * (H - 2 * P);
  const curve = (k: number) => {
    const pts: string[] = [];
    for (let m = 1; m <= 5.001; m += 0.05) { const l = k / m; if (l >= 1 && l <= 5) pts.push(`${x(m).toFixed(1)},${y(l).toFixed(1)}`); }
    return pts.join(" ");
  };
  const svg = useRef<SVGSVGElement>(null);
  const [tip, setTip] = useState<any>(null);
  const exportSvg = (png: boolean) => {
    const s = new XMLSerializer().serializeToString(svg.current!);
    const blob = new Blob([s], { type: "image/svg+xml" });
    const url = URL.createObjectURL(blob);
    if (!png) { const a = document.createElement("a"); a.href = url; a.download = "materiality_matrix.svg"; a.click(); return; }
    const img = new Image();
    img.onload = () => { const c = document.createElement("canvas"); c.width = W * 2; c.height = H * 2; const g = c.getContext("2d")!; g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height); g.drawImage(img, 0, 0, c.width, c.height); const a = document.createElement("a"); a.href = c.toDataURL("image/png"); a.download = "materiality_matrix.png"; a.click(); };
    img.src = url;
  };
  const color: Record<string, string> = { High: "#b42318", Medium: "#b54708", Low: "#2f7a3a" };
  const pts = rows.filter((r) => r.magnitude != null && r.likelihood_chosen != null);
  return (
    <div className="card">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <span className="small muted">● risk · ◆ opportunity · dashed curves: score 12 (High) and 8 (Medium). Click a marker for its lineage.</span>
        <div className="row"><button onClick={() => exportSvg(false)}>Export SVG</button><button onClick={() => exportSvg(true)}>Export PNG</button></div>
      </div>
      <svg ref={svg} xmlns="http://www.w3.org/2000/svg" width={W} height={H} viewBox={`0 0 ${W} ${H}`} style={{ maxWidth: "100%", height: "auto", fontFamily: "Inter, Arial, sans-serif" }}>
        <rect x={0} y={0} width={W} height={H} fill="#fff" />
        {[1, 2, 3, 4, 5].map((v) => (
          <g key={v}>
            <line x1={x(v)} x2={x(v)} y1={y(1)} y2={y(5)} stroke="#e6ebe8" />
            <line x1={x(1)} x2={x(5)} y1={y(v)} y2={y(v)} stroke="#e6ebe8" />
            <text x={x(v)} y={H - P + 18} fontSize={12} textAnchor="middle" fill="#5d6965">{v}</text>
            <text x={P - 12} y={y(v) + 4} fontSize={12} textAnchor="end" fill="#5d6965">{v}</text>
          </g>
        ))}
        <polyline points={curve(12)} fill="none" stroke="#b42318" strokeDasharray="6 4" />
        <polyline points={curve(8)} fill="none" stroke="#b54708" strokeDasharray="6 4" />
        <text x={x(5) - 4} y={y(12 / 5) - 6} fontSize={11} textAnchor="end" fill="#b42318">score 12</text>
        <text x={x(5) - 4} y={y(8 / 5) - 6} fontSize={11} textAnchor="end" fill="#b54708">score 8</text>
        <text x={W / 2} y={H - 8} fontSize={12} textAnchor="middle" fill="#1d2422">Magnitude</text>
        <text x={14} y={H / 2} fontSize={12} textAnchor="middle" fill="#1d2422" transform={`rotate(-90 14 ${H / 2})`}>Likelihood (chosen horizon)</text>
        {pts.map((r) => {
          const cx = x(r.magnitude), cy = y(r.likelihood_chosen), c = color[r.rating] || "#555";
          const common = { fill: c, fillOpacity: 0.85, stroke: "#fff", strokeWidth: 1.5, style: { cursor: "pointer" },
            onClick: () => onPick(r.row_id), onMouseMove: (e: any) => setTip({ x: e.clientX, y: e.clientY, r }), onMouseLeave: () => setTip(null) };
          return (
            <g key={r.row_id}>
              {r.side === "opportunity" ? <rect x={cx - 8} y={cy - 8} width={16} height={16} transform={`rotate(45 ${cx} ${cy})`} {...common} /> : <circle cx={cx} cy={cy} r={9} {...common} />}
              <text x={cx + 12} y={cy + 4} fontSize={11} fill="#1d2422">{r.code}</text>
            </g>
          );
        })}
      </svg>
      {tip && <div className="tip" style={{ left: tip.x + 12, top: tip.y + 12 }}><b>{tip.r.code}</b> {tip.r.name}<br />L {fmt.num(tip.r.likelihood_chosen)} × M {fmt.num(tip.r.magnitude)} = <b>{fmt.num(tip.r.score)}</b> ({tip.r.rating})<br />Horizon {tip.r.chosen_horizon} · click for lineage</div>}
    </div>
  );
}

function Lineage({ runId, rowId, onClose }: any) {
  const q = useQuery({ queryKey: ["lineage", runId, rowId], queryFn: () => api(`/runs/${runId}/lineage/row/${rowId}`) });
  const d = q.data;
  return (
    <Drawer title={d ? `Lineage · ${d.result.code}` : "Lineage"} onClose={onClose}>
      {!d && <p className="muted">Loading…</p>}
      {d && (
        <>
          <div className="alert info">Score <b>{fmt.num(d.result.score)}</b> = L at {d.result.chosen_horizon} term <b>{fmt.num(d.result.likelihood_chosen)}</b> × M <b>{fmt.num(d.result.magnitude)}</b> → <b>{d.result.rating}</b>. From run #{d.run.run_no} (input hash {d.run.input_hash.slice(0, 12)}…).</div>
          <h3>Likelihood per horizon</h3>
          <p>{["short", "medium", "long"].map((h) => `${h}: ${fmt.num(d.result.likelihood[h])}`).join(" · ")} {d.inputs.event_basis === "historical_forward" && <span className="small muted">(short-term occurrence used: {d.result.occurrence_short_used})</span>}</p>
          <h3>Factors: value, who entered it, when and why</h3>
          <table><thead><tr><th>Factor</th><th className="num">Value</th><th className="num">Weight</th><th>Last change</th><th>Reason</th></tr></thead>
            <tbody>{d.factors.map((f: any) => {
              const w = d.weights.likelihood[f.field.startsWith("occurrence") ? "occurrence" : f.field] ?? d.weights.magnitude[f.field];
              return <tr key={f.field}><td>{f.field.replace(/_/g, " ")}</td><td className="num">{f.value ?? "–"}</td><td className="num">{w != null ? `${(w * 100).toFixed(0)}%` : ""}</td>
                <td className="small">{f.last_change ? `${f.last_change.by || "system"} · ${fmt.dt(f.last_change.at)}` : "–"}</td><td className="small">{f.last_change?.reason || "–"}</td></tr>;
            })}</tbody></table>
          <h3>Citations</h3>
          {d.citations.length === 0 && <p className="muted">No citations on this row.</p>}
          {d.citations.map((c: any, i: number) => <p key={i} className="small">📄 {c.document} · v{c.version} · p.{c.page || "–"} {c.quote && `“${c.quote}”`} <span className="muted">({c.field}, sha {c.sha256.slice(0, 10)}…)</span></p>)}
        </>
      )}
    </Drawer>
  );
}

function CountLineage({ runId, rating, onClose, onPick }: any) {
  const q = useQuery({ queryKey: ["count", runId, rating], queryFn: () => api(`/runs/${runId}/lineage/rating/${rating}`) });
  return (
    <Drawer title={`${q.data?.count ?? ""} ${rating} rows: what builds this count`} onClose={onClose}>
      <table><thead><tr><th>Row</th><th className="num">Score</th></tr></thead>
        <tbody>{(q.data?.rows || []).map((r: any) => <tr key={r.row_id} className="click" onClick={() => onPick(r.row_id)}><td>{r.code}</td><td className="num">{fmt.num(r.score)}</td></tr>)}</tbody></table>
    </Drawer>
  );
}

const DECISIONS = ["Report", "Do not report", "Describe under risk management"];

/** US-13.2: a decision per Medium row, with decision maker, date and rationale. Needed before Validated (Q15). */
function Decisions({ eid, medium }: { eid: string; medium: any[] }) {
  const qc = useQueryClient();
  const rows = useQuery({ queryKey: ["rows", eid], queryFn: () => api<any>(`/engagements/${eid}/rows`) });
  const [edit, setEdit] = useState<any>(null);
  const save = useMutation({
    mutationFn: (b: any) => api(`/rows/${b.id}/decision`, { body: b }),
    onSuccess: () => { setEdit(null); qc.invalidateQueries({ queryKey: ["rows", eid] }); },
  });
  const live: Record<string, any> = Object.fromEntries((rows.data?.rows || []).map((r: any) => [r.id, r]));
  const open = medium.filter((m) => !live[m.row_id]?.decision).length;
  return (
    <>
      <p className="muted">Medium rows are borderline. In the validation workshop, record what the bank decided for each one. The engagement cannot move to Validated until every Medium row has a decision (check Q15).{" "}
        <b>{open === 0 ? "All decided." : `${open} still open.`}</b></p>
      <ErrorBox error={save.error} />
      <div className="tablewrap"><table>
        <thead><tr><th>Row</th><th>Topic</th><th className="num">Score</th><th>Distance to High</th><th>Decision</th><th>Decided by</th><th>Rationale</th><th></th></tr></thead>
        <tbody>{medium.map((m) => {
          const r = live[m.row_id] || {};
          const e = edit?.id === m.row_id ? edit : null;
          return (
            <tr key={m.row_id}>
              <td><b>{m.code}</b></td><td>{m.name}</td><td className="num">{fmt.num(m.score)}</td><td className="small" style={{ maxWidth: 320 }}>{m.distance_to_high.slice(0, 2).join("; ") || "–"}{m.distance_to_high.length > 2 && ` (+${m.distance_to_high.length - 2} more)`}</td>
              {e ? (<>
                <td><select value={e.decision || ""} onChange={(x) => setEdit({ ...e, decision: x.target.value })}><option value="">Choose…</option>{DECISIONS.map((d) => <option key={d}>{d}</option>)}</select></td>
                <td><input placeholder="e.g. CRO" value={e.decision_maker || ""} onChange={(x) => setEdit({ ...e, decision_maker: x.target.value })} /></td>
                <td><input placeholder="Why" value={e.decision_rationale || ""} onChange={(x) => setEdit({ ...e, decision_rationale: x.target.value })} /></td>
                <td><button className="primary" disabled={!e.decision || !e.decision_maker || !e.decision_rationale} onClick={() => save.mutate(e)}>Save</button></td>
              </>) : (<>
                <td>{r.decision ? <Badge v={r.decision} /> : <span className="badge b-warning">open</span>}</td>
                <td className="small">{r.decision_maker || "–"}{r.decided_at && <div className="muted">{fmt.d(r.decided_at)}</div>}</td>
                <td className="small">{r.decision_rationale || "–"}</td>
                <td><button className="link" onClick={() => setEdit({ id: m.row_id, decision: r.decision, decision_maker: r.decision_maker, decision_rationale: r.decision_rationale, row_version: r.row_version })}>{r.decision ? "Change" : "Decide"}</button></td>
              </>)}
            </tr>
          );
        })}</tbody>
      </table></div>
    </>
  );
}

const show = (v: any) => (v === null || v === undefined || v === "" ? "–" : v === true ? "yes" : v === false ? "no" : String(v));

/** US-2.9: two runs side by side, with the reasons taken from the audit log. */
function Compare({ runId, runs }: { runId: string; runs: any[] }) {
  const others = runs.filter((r) => r.id !== runId);
  const [other, setOther] = useState<string>("");
  const pick = other || others[0]?.id || "";
  const c = useQuery({ queryKey: ["compare", runId, pick], queryFn: () => api<any>(`/runs/${runId}/compare/${pick}`), enabled: !!pick });
  const [all, setAll] = useState(false);
  if (!others.length) return <p className="muted">Only one run so far. Run the engine again after changing inputs, then compare the two runs here.</p>;
  const d = c.data;
  const rows = d ? d.rows.filter((r: any) => all || r.status !== "same") : [];
  return (
    <>
      <div className="row"><span>Compare with</span>
        <select value={pick} onChange={(e) => setOther(e.target.value)} style={{ width: 260 }}>
          {others.map((r) => <option key={r.id} value={r.id}>Run #{r.run_no} · {fmt.dt(r.created_at)}</option>)}</select>
        <label className="small"><input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} /> show unchanged rows</label></div>
      <ErrorBox error={c.error} />
      {d && (
        <>
          <p className="small muted">Run #{d.a.run_no} → run #{d.b.run_no}. Ratings {Object.entries(d.ratings.before || {}).map(([k, v]) => `${k} ${v}`).join(", ")} → {Object.entries(d.ratings.after || {}).map(([k, v]) => `${k} ${v}`).join(", ")}.
            {d.library_changed && " The library version changed."}{d.parameters_changed.length > 0 && ` Parameters changed: ${d.parameters_changed.join(", ")}.`}</p>
          <h3>Scoring rows</h3>
          {rows.length === 0 ? <p className="muted">No scoring row changed between these runs.</p> : (
            <div className="tablewrap"><table>
              <thead><tr><th>Row</th><th>Topic</th><th>Before</th><th>After</th><th>What changed, by whom and why</th></tr></thead>
              <tbody>{rows.map((r: any) => (
                <tr key={r.code}><td><b>{r.code}</b>{r.status !== "changed" && r.status !== "same" && <span className="badge b-warning" style={{ marginLeft: 4 }}>{r.status}</span>}</td><td>{r.name}</td>
                  <td>{r.before ? <>{fmt.num(r.before.score)} <Badge v={r.before.rating} /></> : "–"}</td>
                  <td>{r.after ? <>{fmt.num(r.after.score)} <Badge v={r.after.rating} /></> : "–"}</td>
                  <td className="small">{r.inputs.length === 0 ? "–" : r.inputs.map((i: any) => (
                    <div key={i.field}><b>{i.field.replace(/_/g, " ")}</b> {show(i.before)} → {show(i.after)}
                      {i.changes.map((c: any, k: number) => <div key={k} className="muted">{c.by} · {fmt.d(c.at)}{c.reason ? ` · “${c.reason}”` : ""}</div>)}</div>))}</td></tr>))}</tbody>
            </table></div>
          )}
          {d.topics.length > 0 && (<>
            <h3>Topics</h3>
            <div className="tablewrap"><table>
              <thead><tr><th>Topic</th><th>Role before</th><th>Role after</th><th>What changed, by whom and why</th></tr></thead>
              <tbody>{d.topics.map((t: any) => (
                <tr key={t.code}><td><b>{t.code}</b> {t.name}</td><td>{show(t.role_before)}</td><td>{show(t.role_after)}</td>
                  <td className="small">{t.inputs.map((i: any) => (
                    <div key={i.field}><b>{i.field.replace(/_/g, " ")}</b> {show(i.before)} → {show(i.after)}
                      {i.changes.map((c: any, k: number) => <div key={k} className="muted">{c.by} · {fmt.d(c.at)}{c.reason ? ` · “${c.reason}”` : ""}</div>)}</div>))}</td></tr>))}</tbody>
            </table></div></>)}
        </>
      )}
    </>
  );
}
