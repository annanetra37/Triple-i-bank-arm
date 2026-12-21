import { Link } from "react-router-dom";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, download, fmt } from "../api";
import { useAuth } from "../auth";
import { useEngagement } from "../hooks";
import { ErrorBox, Info } from "../components/ui";

export default function Exports() {
  const { eid } = useEngagement();
  const { has } = useAuth();
  const qc = useQueryClient();
  const runs = useQuery({ queryKey: ["runs", eid], queryFn: () => api<any[]>(`/engagements/${eid}/runs`) });
  const exps = useQuery({ queryKey: ["exports", eid], queryFn: () => api<any[]>(`/engagements/${eid}/exports`) });
  const [runId, setRunId] = useState("");
  const [recipient, setRecipient] = useState("");
  const [kind, setKind] = useState("client_workbook");
  const m = useMutation({
    mutationFn: () => api(`/engagements/${eid}/exports`, { body: { run_id: runId || runs.data?.find((r) => r.status === "done")?.id, recipient: recipient || null, kind } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["exports", eid] }),
  });
  const err: any = m.error;
  return (
    <>
      <h1>Client exports and export register <Info term="exports" /></h1>
      <p className="muted">The client workbook holds values only, with a cover showing the version, run and hashes. The version number increases automatically and every export is recorded. Export is blocked while quality checks show errors.</p>
      {has("lead_reviewer") ? (
        <div className="card">
          <div className="grid g4">
            <div className="field"><label>Run <Info term="run" /></label><select value={runId} onChange={(e) => setRunId(e.target.value)}>
              {(runs.data || []).filter((r) => r.status === "done").map((r) => <option key={r.id} value={r.id}>Run #{r.run_no} · {fmt.dt(r.created_at)}</option>)}</select></div>
            <div className="field"><label>What to export</label><select value={kind} onChange={(e) => setKind(e.target.value)}>
              <option value="client_workbook">Client workbook (Excel, values only)</option>
              <option value="word_report">Report draft (Word, by IFRS pillar, gaps marked)</option>
              <option value="slide_pack">Slide pack (PowerPoint: funnel, matrix, list, next steps)</option></select></div>
            <div className="field"><label>Recipient (optional)</label><input value={recipient} onChange={(e) => setRecipient(e.target.value)} placeholder="e.g. CFO, Demo Bank" /></div>
            <div className="field"><label>&nbsp;</label><button className="primary" onClick={() => m.mutate()} disabled={m.isPending || !runs.data?.some((r) => r.status === "done")}>Export</button></div>
          </div>
          {err && <div className="alert err">{err.message}{err.detail?.errors && <ul>{err.detail.errors.map((e: any, i: number) => <li key={i}>{e.code}: {e.message}</li>)}</ul>}</div>}
        </div>
      ) : <div className="alert info">Only a lead reviewer can export client files.</div>}
      <ErrorBox error={exps.error} />
      <table>
        <thead><tr><th>Version</th><th>Kind</th><th>File</th><th>Run</th><th>Recipient</th><th>Exported</th><th>SHA-256</th><th>Export ID</th><th /></tr></thead>
        <tbody>{(exps.data || []).map((e) => (
          <tr key={e.id}><td>v{e.version_no}</td><td>{({ client_workbook: "Excel", word_report: "Word", slide_pack: "Slides" } as any)[e.kind] || e.kind}</td><td>{e.filename}</td><td><Link to={`/e/${eid}/results?run=${e.run_id}`} title="Open this run's results: click any number to see where it came from">#{runs.data?.find((r) => r.id === e.run_id)?.run_no ?? "?"} · lineage</Link></td><td>{e.recipient || "–"}</td>
            <td>{fmt.dt(e.created_at)}</td><td className="small" title={e.sha256}>{e.sha256.slice(0, 12)}…</td><td className="small">{e.id.slice(0, 8)}</td>
            <td>{has("lead_reviewer") && <button className="link" onClick={() => download(`/exports/${e.id}/download`, e.filename)}>Download</button>}</td></tr>
        ))}</tbody>
      </table>
    </>
  );
}
