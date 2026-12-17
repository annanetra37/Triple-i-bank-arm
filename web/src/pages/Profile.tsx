import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, fmt } from "../api";
import { useEngagement } from "../hooks";
import { ErrorBox, Info } from "../components/ui";

const FIELDS: [string, string, boolean][] = [
  ["pbt", "Profit before tax (AMD)", true], ["equity", "Equity (AMD)", true], ["total_gross_loans", "Total gross loans (AMD)", true],
  ["reporting_currency", "Reporting currency", false], ["perimeter", "Reporting perimeter", false], ["associates", "Associates / subsidiaries", false],
  ["segments", "Segments", false], ["client_numbers", "Client numbers", false],
];

export default function Profile() {
  const { eid, data, approved } = useEngagement();
  const qc = useQueryClient();
  const [p, setP] = useState<any>({});
  const [h, setH] = useState<any>({});
  const [msg, setMsg] = useState("");
  useEffect(() => { if (data) { setP(data.engagement.profile || {}); setH(data.engagement.horizons || {}); } }, [data]);
  const save = useMutation({
    mutationFn: (body: any) => api(`/engagements/${eid}`, { method: "PATCH", body: { ...body, row_version: data.engagement.row_version } }),
    onSuccess: (r: any) => { setMsg(r.warning || "Saved."); qc.invalidateQueries({ queryKey: ["engagement", eid] }); },
  });
  if (!data) return null;
  const ro = approved(0);
  const cites = p.citations || {};
  return (
    <>
      <h1>Bank profile and time horizons</h1>
      <p className="muted">Step 0. Enter the key facts once; financial anchors and texts use them. Each figure needs a citation (document, page).</p>
      {ro && <div className="alert info">Step 0 is approved and read-only. Reopen it from the dashboard to edit.</div>}
      {msg && <div className="alert ok">{msg}</div>}
      <ErrorBox error={save.error} />
      <div className="card">
        <h3>Bank profile</h3>
        <div className="grid g2">
          {FIELDS.map(([k, l, money]) => (
            <div key={k} className="field">
              <label>{l}</label>
              <div className="row" style={{ flexWrap: "nowrap" }}>
                <input disabled={ro} value={p[k] ?? ""} onChange={(e) => setP({ ...p, [k]: money ? e.target.value.replace(/[^0-9-]/g, "") : e.target.value })} />
                <input disabled={ro} style={{ width: 180 }} placeholder="Source: D01 p.45" value={cites[k] ?? ""} onChange={(e) => setP({ ...p, citations: { ...cites, [k]: e.target.value } })} />
              </div>
              {money && p[k] && <div className="small muted">{fmt.amd(p[k])} AMD · {fmt.bn(p[k])}</div>}
            </div>
          ))}
        </div>
        <button className="primary" disabled={ro} onClick={() => save.mutate({ profile: p })}>Save profile</button>
        {data.financial_anchors_amd && (
          <>
            <h3>Financial magnitude anchors (from PBT) <Info term="anchors" text="Each financial score 1–5 corresponds to a % of profit before tax set in the library method parameters." /></h3>
            <table><thead><tr><th>Score</th><th className="num">Threshold (AMD)</th><th className="num">AMD bn</th></tr></thead>
              <tbody>{Object.entries(data.financial_anchors_amd).map(([k, v]: any) => <tr key={k}><td>{k}</td><td className="num">{fmt.amd(v)}</td><td className="num">{fmt.bn(v)}</td></tr>)}</tbody></table>
          </>
        )}
      </div>
      <div className="card">
        <h3>Time horizons (IFRS S1 ¶30) <Info term="horizon" /></h3>
        <p className="small muted">Defaults: short ≤ 1 year, medium 1–5 years, long &gt; 5 years. Link each horizon to the bank's planning cycle. Changing horizons after scoring starts needs a reason.</p>
        <div className="grid g3">
          <div className="field"><label>Short term ends after (years)</label><input disabled={ro} type="number" value={h.short_years ?? 1} onChange={(e) => setH({ ...h, short_years: +e.target.value })} /></div>
          <div className="field"><label>Medium term ends after (years)</label><input disabled={ro} type="number" value={h.medium_years ?? 5} onChange={(e) => setH({ ...h, medium_years: +e.target.value })} /></div>
          <div />
          <div className="field"><label>Short: link to planning</label><input disabled={ro} value={h.short_link ?? ""} onChange={(e) => setH({ ...h, short_link: e.target.value })} /></div>
          <div className="field"><label>Medium: link to planning</label><input disabled={ro} value={h.medium_link ?? ""} onChange={(e) => setH({ ...h, medium_link: e.target.value })} /></div>
          <div className="field"><label>Long: link to planning</label><input disabled={ro} value={h.long_link ?? ""} onChange={(e) => setH({ ...h, long_link: e.target.value })} /></div>
        </div>
        <button className="primary" disabled={ro} onClick={() => save.mutate({ horizons: h })}>Save horizons</button>
      </div>
    </>
  );
}
