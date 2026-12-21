import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, fmt } from "../api";
import { useEngagement } from "../hooks";
import { Citations } from "../components/Citations";
import { History } from "../components/History";
import { Badge, ErrorBox, Info, ScorePick, Tabs } from "../components/ui";

const L_FACTORS: [string, string][] = [["reach", "Reach"], ["business_lines", "Business lines"], ["own_operations", "Own operations"], ["momentum", "Momentum"]];
const M_DIMS: [string, string][] = [["financial", "Financial"], ["strategic", "Strategic"], ["regulatory", "Regulatory"], ["operational", "Operational"], ["reputational", "Reputational"]];

export default function Scoring() {
  const { eid, data, approved } = useEngagement();
  const q = useQuery({ queryKey: ["rows", eid], queryFn: () => api(`/engagements/${eid}/rows`) });
  const [sel, setSel] = useState<string | null>(null);
  const rows: any[] = q.data?.rows || [];
  useEffect(() => { if (!sel && rows.length) setSel(rows[0].id); }, [rows, sel]);
  const row = rows.find((r) => r.id === sel);
  return (
    <>
      <h1>Scoring</h1>
      <p className="muted">For each row pick the likelihood factors per horizon and the magnitude dimensions. The preview uses the same engine as the official run. Changing a factor that already has a value asks for a reason.</p>
      <ErrorBox error={q.error} />
      <div style={{ display: "grid", gridTemplateColumns: "300px 1fr", gap: 16 }}>
        <div className="tablewrap" style={{ maxHeight: "78vh" }}>
          <table><thead><tr><th>Row</th><th className="num">Score</th><th>Rating</th></tr></thead>
            <tbody>{rows.map((r) => (
              <tr key={r.id} className="click" style={r.id === sel ? { background: "var(--brand-soft)" } : {}} onClick={() => setSel(r.id)}>
                <td><b>{r.code}</b><div className="small muted">{r.candidate_name}</div>{(r.provisional || r.open_requests.length > 0) && <span className="badge b-warning">provisional</span>}</td>
                <td className="num">{fmt.num(r.preview.score)}</td><td><Badge v={r.preview.rating} /></td>
              </tr>))}
              {rows.length === 0 && <tr><td colSpan={3} className="muted">No rows yet. Create candidates in Grouping.</td></tr>}
            </tbody></table>
        </div>
        {row && <RowEditor key={row.id} eid={eid} row={row} params={q.data.parameters} anchors={data?.financial_anchors_amd} readOnly={approved(8)} />}
      </div>
    </>
  );
}

function RowEditor({ eid, row, params, anchors, readOnly }: any) {
  const qc = useQueryClient();
  const [tab, setTab] = useState("factors");
  const [draft, setDraft] = useState<any>(row);
  const [preview, setPreview] = useState<any>(row.preview);
  const [text, setText] = useState({ event_description: row.event_description || "", rationale: row.rationale || "", provisional_reason: row.provisional_reason || "" });
  const topics = useQuery({ queryKey: ["topics", eid], queryFn: () => api(`/engagements/${eid}/topics`) });
  useEffect(() => { setDraft(row); setPreview(row.preview); }, [row]);
  const save = useMutation({
    mutationFn: (body: any) => api(`/rows/${row.id}`, { method: "PATCH", body: { ...body, row_version: row.row_version } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["rows", eid] }),
    onError: () => { setDraft(row); setPreview(row.preview); },
  });
  const render = useMutation({
    mutationFn: async () => {
      const call = (t: string) => api<any>(`/engagements/${eid}/render-text`, { body: { text: t, row_id: row.id } });
      return { rationale: await call(text.rationale || ""), event: text.event_description ? await call(text.event_description) : null };
    },
  });
  const change = async (k: string, v: any) => {
    const next = { ...draft, [k]: v };
    setDraft(next);
    try { setPreview(await api(`/engagements/${eid}/preview`, { body: { row: next } })); } catch { /* preview only */ }
    save.mutate({ [k]: v });
  };
  const side = row.side === "opportunity" ? "opportunity" : "risk";
  const anchorText = (n: number) => params.anchors?.[String(n)]?.[side];
  const opp = row.side === "opportunity";
  return (
    <div>
      <div className="card">
        <div className="row" style={{ justifyContent: "space-between" }}>
          <div><h2 style={{ margin: 0 }}>{row.code} · {row.candidate_name}</h2><span className="muted small">{opp ? "Opportunity" : "Risk"} row</span></div>
          <div className="row">
            {["short", "medium", "long"].map((h) => <div key={h} className="kpi" style={{ padding: "6px 10px" }}><div className="l">L {h}</div><div className="v" style={{ fontSize: 18 }}>{fmt.num(preview.likelihood[h])}</div></div>)}
            <div className="kpi" style={{ padding: "6px 10px" }}><div className="l">Magnitude</div><div className="v" style={{ fontSize: 18 }}>{fmt.num(preview.magnitude)}</div></div>
            <div className="kpi" style={{ padding: "6px 10px" }}><div className="l">Score ({preview.chosen_horizon || "–"}) <Info term="score" /></div><div className="v" style={{ fontSize: 18 }}>{fmt.num(preview.score)}</div></div>
            <div className="kpi" style={{ padding: "6px 10px" }}><div className="l">Rating</div><div className="v" style={{ fontSize: 18 }}><Badge v={preview.rating} /></div></div>
          </div>
        </div>
        <div className="small muted" style={{ marginTop: 6 }}>
          Material in: {preview.material_in?.length ? preview.material_in.join(", ") : "no horizon (L×M < 12)"} · proposed horizon {preview.proposed_horizon || "–"}
          {preview.distance_to_high?.length > 0 && <> · <b>Distance to High:</b> {preview.distance_to_high.join("; ")}</>}
        </div>
        {readOnly && <div className="alert info" style={{ marginTop: 8 }}>Step 8 is approved: read-only.</div>}
        <ErrorBox error={save.error} />
      </div>
      <Tabs value={tab} onChange={setTab} tabs={[["factors", "Factors"], ["text", "Event and rationale"], ["evidence", "Evidence"], ["history", "History"]]} />
      {tab === "factors" && (
        <div className="grid g2">
          <div className="card">
            <h3>Likelihood <Info term="likelihood" text={`Formula: L = Σ weight × factor (${side} weights). Opportunity cap: if occurrence in the horizon is below 3, L ≤ 2.`} /></h3>
            <div className="field"><label>Event basis</label>
              <select disabled={readOnly} value={draft.event_basis} onChange={(e) => change("event_basis", e.target.value)}>
                <option value="forward">Forward-looking only</option><option value="historical_forward">Historical + forward-looking</option></select></div>
            {draft.event_basis === "historical_forward" && <div className="field"><label>Historical events (short-term occurrence uses the higher of the two)</label><ScorePick disabled={readOnly} allowBlank value={draft.historical} onChange={(v) => change("historical", v)} /></div>}
            {[["occurrence_short", "Occurrence: short term"], ["occurrence_medium", "Occurrence: medium term"], ["occurrence_long", "Occurrence: long term"], ...L_FACTORS].map(([k, l]) => (
              <div className="field" key={k}>
                <label>{l} <span className="muted">(weight {(params.likelihood_weights[side][k.startsWith("occurrence") ? "occurrence" : k] * 100).toFixed(0)}%)</span> <Info term={k.startsWith("occurrence") ? "occurrence" : k} /></label>
                <ScorePick disabled={readOnly} allowBlank value={draft[k]} onChange={(v) => change(k, v)} />
                {draft[k] && <div className="small muted">{anchorText(draft[k])}</div>}
              </div>
            ))}
            <div className="field"><label>Chosen horizon (proposed: {preview.proposed_horizon || "–"}) <Info term="horizon" text="The proposed horizon is the one with the highest likelihood. Choosing another needs a reason." /></label>
              <select disabled={readOnly} value={draft.chosen_horizon || ""} onChange={(e) => change("chosen_horizon", e.target.value || null)}>
                <option value="">Use proposed</option>{["short", "medium", "long"].map((h) => <option key={h}>{h}</option>)}</select></div>
          </div>
          <div className="card">
            <h3>Magnitude <Info term="magnitude" text="Leave a dimension blank (–) if it does not apply; the weights of the others are rescaled. Blank is common for opportunities." /></h3>
            {M_DIMS.map(([k, l]) => (
              <div className="field" key={k}>
                <label>{l} <span className="muted">(weight {(params.magnitude_weights[k] * 100).toFixed(0)}%)</span>{k === "financial" && <> <Info term="financial" /></>}</label>
                <ScorePick disabled={readOnly} allowBlank value={draft[k]} onChange={(v) => change(k, v)} />
                {k === "financial" && anchors && <div className="small muted">AMD bands: {Object.entries(anchors).map(([s, v]: any) => `${s}: ≥${fmt.bn(v)}`).join(" · ")}</div>}
                {draft[k] && k !== "financial" && <div className="small muted">{anchorText(draft[k])}</div>}
              </div>
            ))}
            {opp && (
              <div className="field"><label>Source topic (required for opportunities, Q05)</label>
                <select disabled={readOnly} value={draft.source_topic_id || ""} onChange={(e) => change("source_topic_id", e.target.value || null)}>
                  <option value="">–</option>{(topics.data?.topics || []).filter((t: any) => t.layer3.final_role === "Lead").map((t: any) => <option key={t.topic_id} value={t.topic_id}>{t.code} {t.name}</option>)}</select></div>
            )}
            <p className="small muted">Rating: High if score ≥ {params.thresholds.high_score}; Medium if score ≥ {params.thresholds.medium_score} or M ≥ {params.thresholds.medium_magnitude}; Low otherwise.</p>
          </div>
        </div>
      )}
      {tab === "text" && (
        <div className="card">
          <div className="alert info">Never type score numbers in text. Use placeholders: <code>{"{row.score}"}</code>, <code>{"{row.rating}"}</code>, <code>{"{row.magnitude}"}</code>, <code>{"{row.chosen_horizon}"}</code>, <code>{"{pct_pbt}"}</code>. Typed digits next to score words fail quality check Q01 and block export.</div>
          <div className="field"><label>Event description</label><textarea disabled={readOnly} value={text.event_description} onChange={(e) => setText({ ...text, event_description: e.target.value })} /></div>
          <div className="field"><label>Rationale <Info label="Writing the rationale" text="Explain why you chose these values. Use placeholders such as {row.score}, {row.rating} or {pct_pbt} instead of typing numbers; typed numbers next to score words fail check Q01." /></label><textarea disabled={readOnly} style={{ minHeight: 120 }} value={text.rationale} onChange={(e) => setText({ ...text, rationale: e.target.value })} /></div>
          <div className="grid g2">
            <div className="field"><label>Provisional <Info term="provisional" /></label><select disabled={readOnly} value={draft.provisional ? "yes" : "no"} onChange={(e) => setDraft({ ...draft, provisional: e.target.value === "yes" })}><option value="no">No</option><option value="yes">Yes</option></select></div>
            <div className="field"><label>Provisional reason</label><input disabled={readOnly} value={text.provisional_reason} onChange={(e) => setText({ ...text, provisional_reason: e.target.value })} /></div>
          </div>
          <div className="field"><label>Linked request codes (open requests make the row provisional automatically)</label>
            <input disabled={readOnly} defaultValue={(row.linked_request_codes || []).join(", ")} onBlur={(e) => save.mutate({ linked_request_codes: e.target.value.split(",").map((s) => s.trim()).filter(Boolean) })} /></div>
          {opp && <p className="small">Funding sources on this row: <b>{(row.funding_sources || []).join(", ") || "none"}</b>. Allocate them on the Loan book page (each source to one row only, Q12).</p>}
          <div className="row"><button className="primary" disabled={readOnly} onClick={() => save.mutate({ ...text, provisional: draft.provisional })}>Save text</button>
            <button onClick={() => render.mutate()} disabled={render.isPending}>Preview with numbers</button></div>
          {render.data && (
            <div className="alert info" style={{ marginTop: 10, whiteSpace: "pre-wrap" }}>
              <b>As it will read in the export (current inputs):</b>
              {render.data.event && <p><i>Event:</i> {render.data.event.text}</p>}
              <p><i>Rationale:</i> {render.data.rationale.text || "–"}</p>
              {[...(render.data.event?.unknown || []), ...render.data.rationale.unknown].length > 0 &&
                <p className="small">Unknown placeholders, left as typed: {[...(render.data.event?.unknown || []), ...render.data.rationale.unknown].join(", ")}</p>}
            </div>
          )}
          {row.open_requests.length > 0 && <p className="small">Open linked requests: {row.open_requests.join(", ")}</p>}
        </div>
      )}
      {tab === "evidence" && (
        <div className="card">
          <h3>Rationale citations <Info term="citation" /></h3><Citations eid={eid} objectType="scoring_row" objectId={row.id} field="rationale" readOnly={readOnly} />
          <h3>Financial magnitude citations</h3><Citations eid={eid} objectType="scoring_row" objectId={row.id} field="financial" readOnly={readOnly} />
        </div>
      )}
      {tab === "history" && <History objectId={row.id} />}
    </div>
  );
}
