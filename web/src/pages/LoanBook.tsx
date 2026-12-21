import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, fmt } from "../api";
import { useEngagement } from "../hooks";
import { ErrorBox, Tabs, Info } from "../components/ui";
import Funding from "../components/Funding";

export default function LoanBook() {
  const { eid, approved } = useEngagement();
  const qc = useQueryClient();
  const ds = useQuery({ queryKey: ["loanbook", eid], queryFn: () => api<any[]>(`/engagements/${eid}/loanbook`) });
  const [file, setFile] = useState<File | null>(null);
  const [insp, setInsp] = useState<any>(null);
  const [asOf, setAsOf] = useState(new Date().toISOString().slice(0, 10));
  const [fsTotal, setFsTotal] = useState("");
  const [tab, setTab] = useState("sector");
  const inspect = useMutation({
    mutationFn: (f: File) => { const fd = new FormData(); fd.append("file", f); return api(`/engagements/${eid}/loanbook/inspect`, { form: fd }); },
    onSuccess: setInsp,
  });
  const upload = useMutation({
    mutationFn: () => { const fd = new FormData(); fd.append("file", file!); fd.append("mapping", JSON.stringify(insp.mapping)); fd.append("as_of", asOf); if (fsTotal) fd.append("fs_total_loans", fsTotal); return api(`/engagements/${eid}/loanbook`, { form: fd }); },
    onSuccess: () => { setInsp(null); setFile(null); qc.invalidateQueries({ queryKey: ["loanbook", eid] }); },
  });
  const note = useMutation({
    mutationFn: ({ id, text }: any) => api(`/loanbook/${id}`, { method: "PATCH", body: { reconciliation_note: text } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["loanbook", eid] }),
  });
  const latest = ds.data?.[0];
  const t = latest?.tables;
  const tables: Record<string, any[]> = t ? { sector: t.by_sector, esg: t.by_esg_score, segment: t.by_segment, region: t.by_region, funding: t.by_funding, maturity: t.maturity_buckets } : {};
  return (
    <>
      <h1>Portfolio analytics (loan book)</h1>
      <p className="muted">Step 2. Upload the contract-level extract (Excel or CSV), map its columns once (the mapping is saved per bank), and get cleaned tables. Each upload is an immutable dataset version.</p>
      <ErrorBox error={inspect.error || upload.error || ds.error} />
      {!approved(2) && (
        <div className="card">
          <h3>Upload a new dataset version</h3>
          <input type="file" accept=".csv,.xlsx,.xlsm" onChange={(e) => { const f = e.target.files?.[0]; if (f) { setFile(f); inspect.mutate(f); } }} />
          {insp && (
            <>
              <p className="small muted">{insp.row_count} rows found. Map each template field to a column in the file. Required: {insp.required.join(", ")}.</p>
              <div className="grid g3">
                {insp.template_fields.map((tf: string) => (
                  <div className="field" key={tf}><label>{tf}{insp.required.includes(tf) ? " *" : ""}</label>
                    <select value={insp.mapping[tf] || ""} onChange={(e) => setInsp({ ...insp, mapping: { ...insp.mapping, [tf]: e.target.value || undefined } })}>
                      <option value="">(not in file)</option>{insp.headers.map((h: string) => <option key={h}>{h}</option>)}
                    </select></div>
                ))}
              </div>
              <div className="grid g3">
                <div className="field"><label>Data as of</label><input type="date" value={asOf} onChange={(e) => setAsOf(e.target.value)} /></div>
                <div className="field"><label>Total gross loans in financial statements (AMD)</label><input value={fsTotal} placeholder="defaults to bank profile" onChange={(e) => setFsTotal(e.target.value.replace(/[^0-9]/g, ""))} /></div>
              </div>
              <button className="primary" onClick={() => upload.mutate()} disabled={upload.isPending}>Process and save dataset</button>
            </>
          )}
        </div>
      )}
      {latest && (
        <>
          <h2>Dataset v{latest.version_no} · {latest.filename} <Info term="dataset" /></h2>
          <p className="small muted">SHA-256 {latest.sha256.slice(0, 16)}… · {latest.row_count} contracts · total {fmt.amd(latest.total_outstanding)} AMD ({fmt.bn(latest.total_outstanding)}) · uploaded {fmt.dt(latest.created_at)}</p>
          <div className="grid g4">
            <div className="kpi"><div className="v">{fmt.pct(t.unclassified_share)}</div><div className="l">Unclassified NACE share {t.unclassified_share > 0.05 && <span className="badge b-warning">above 5% (Q10)</span>}</div></div>
            <div className="kpi"><div className="v">{fmt.pct(t.top10_share)}</div><div className="l">Top-10 client share</div></div>
            <div className="kpi"><div className="v">{fmt.pct(t.top20_share)}</div><div className="l">Top-20 client share</div></div>
            <div className="kpi"><div className="v">{latest.exceptions.length}</div><div className="l">Cleaning exceptions</div></div>
          </div>
          {t.reconciliation && (
            <div className={`alert ${t.reconciliation.within_tolerance ? "ok" : "warn"}`} style={{ marginTop: 12 }}>
              Reconciliation: loan book {fmt.amd(t.reconciliation.loan_book_total)} vs financial statements {fmt.amd(t.reconciliation.fs_total)} AMD,
              difference {fmt.pct(t.reconciliation.difference_pct)} (tolerance {fmt.pct(t.reconciliation.tolerance)}).
              {!t.reconciliation.within_tolerance && (
                <div className="row" style={{ marginTop: 8 }}>
                  <input defaultValue={latest.reconciliation_note || ""} placeholder="Explain the difference (required before step approval, Q09)" id="recnote" />
                  <button onClick={() => note.mutate({ id: latest.id, text: (document.getElementById("recnote") as HTMLInputElement).value })}>Save explanation</button>
                </div>
              )}
            </div>
          )}
          <Tabs value={tab} onChange={setTab} tabs={[["sector", "By sector"], ["esg", "By CBA ESG score"], ["segment", "By segment"], ["region", "By region"], ["funding", "By funding source"], ["maturity", "Maturity buckets"], ["exceptions", "Exceptions"]]} />
          {tab !== "exceptions" ? (
            <table><thead><tr><th>Label</th><th className="num">Amount (AMD)</th><th className="num">Share</th></tr></thead>
              <tbody>{(tables[tab] || []).map((r: any) => <tr key={r.label}><td>{r.label}</td><td className="num">{fmt.amd(r.amount)}</td><td className="num">{fmt.pct(r.share)}</td></tr>)}</tbody></table>
          ) : (
            <div className="tablewrap"><table><thead><tr><th>Row</th><th>Contract</th><th>Rule applied</th><th>Before</th><th>After</th></tr></thead>
              <tbody>{latest.exceptions.map((x: any, i: number) => <tr key={i}><td>{x.row}</td><td>{x.contract_id}</td><td>{x.rule}</td><td>{String(x.before ?? "–")}</td><td>{String(x.after ?? "–")}</td></tr>)}</tbody></table></div>
          )}
          {ds.data!.length > 1 && <p className="small muted">Earlier versions: {ds.data!.slice(1).map((d) => `v${d.version_no} (${fmt.d(d.created_at)})`).join(", ")}</p>}
        </>
      )}
      <Funding eid={eid} readOnly={approved(8)} />
    </>
  );
}
