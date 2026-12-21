import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, download } from "../api";
import { useEngagement } from "../hooks";
import { ErrorBox, Info } from "../components/ui";

const show = (v: any) => (v === null || v === undefined || v === "" ? "–" : v === true ? "yes" : v === false ? "no" : String(v));

/** US-15.1: download any table, edit it in Excel, upload it, check the preview, then save with one reason. */
export default function ExcelImport() {
  const { eid, locked } = useEngagement();
  const qc = useQueryClient();
  const tables = useQuery({ queryKey: ["tables", eid], queryFn: () => api<any[]>(`/engagements/${eid}/tables`) });
  const [table, setTable] = useState("documents");
  const [file, setFile] = useState<File | null>(null);
  const [done, setDone] = useState<any>(null);
  const send = (commit: boolean) => {
    const fd = new FormData(); fd.append("file", file!); fd.append("commit", String(commit));
    return api<any>(`/engagements/${eid}/tables/${table}/import`, { form: fd });
  };
  const preview = useMutation({ mutationFn: () => send(false), onSuccess: () => setDone(null) });
  const commit = useMutation({
    mutationFn: () => send(true),
    onSuccess: (r) => { setDone(r); preview.reset(); setFile(null); qc.invalidateQueries(); },
  });
  const p = preview.data;
  const spec = tables.data?.find((t) => t.key === table);
  return (
    <>
      <h1>Excel import and export <Info label="Excel round trip" text="Download a table, edit the green columns in Excel, and upload the file again. You see every change before anything is saved. One reason covers the whole import and is recorded on every change." /></h1>
      <p className="muted">For bulk work: fill many rows in Excel instead of one by one. Nothing is saved until you check the preview and click Save.</p>
      <div className="card">
        <h3>1. Choose a table and download it</h3>
        <div className="row">
          <select value={table} onChange={(e) => { setTable(e.target.value); preview.reset(); setDone(null); }} style={{ width: 320 }}>
            {(tables.data || []).map((t) => <option key={t.key} value={t.key}>{t.title}</option>)}
          </select>
          <button onClick={() => download(`/engagements/${eid}/tables/${table}.xlsx`, `${table}.xlsx`)}>Download Excel</button>
        </div>
        {spec?.note && <p className="small muted">{spec.note}{spec.can_archive && " To archive a row, write yes in the Archive column."}</p>}
        <h3>2. Upload your edited file</h3>
        <div className="row">
          <input type="file" accept=".xlsx" onChange={(e) => { setFile(e.target.files?.[0] || null); preview.reset(); setDone(null); }} />
          <button className="primary" disabled={!file || preview.isPending || locked} onClick={() => preview.mutate()}>Show changes</button>
        </div>
        {locked && <p className="small muted">This engagement is locked, so nothing can be imported.</p>}
        <ErrorBox error={tables.error || preview.error || commit.error} />
      </div>
      {p && (
        <div className="card">
          <h3>3. Check the changes</h3>
          <div className="grid g4">
            <div className="kpi"><div className="v">{p.added.length}</div><div className="l">Added</div></div>
            <div className="kpi"><div className="v">{p.changed.length}</div><div className="l">Changed</div></div>
            <div className="kpi"><div className="v">{p.archived.length}</div><div className="l">Archived</div></div>
            <div className="kpi"><div className="v">{p.problems.length}</div><div className="l">Problems</div></div>
          </div>
          {p.problems.length > 0 && (
            <div className="alert err"><b>Fix these in Excel and upload again:</b>
              <ul>{p.problems.map((x: any, i: number) => <li key={i}>Line {x.line}{x.code ? ` (${x.code})` : ""}: {x.message}</li>)}</ul></div>
          )}
          {p.not_in_file.length > 0 && <p className="small muted">Not in your file, left as they are: {p.not_in_file.join(", ")}</p>}
          {(p.added.length + p.changed.length + p.archived.length) > 0 ? (
            <table>
              <thead><tr><th>Line</th><th>Code</th><th>What</th><th>Before</th><th>After</th></tr></thead>
              <tbody>
                {p.added.map((a: any) => <tr key={"a" + a.code}><td>{a.line}</td><td><b>{a.code}</b></td><td><span className="badge b-done">Added</span></td><td>–</td>
                  <td className="small">{Object.entries(a.values).filter(([, v]) => v !== null && v !== "").map(([k, v]) => `${k}: ${show(v)}`).join(" · ")}</td></tr>)}
                {p.changed.flatMap((c: any) => c.fields.map((f: any, i: number) => (
                  <tr key={c.code + f.field}><td>{i === 0 ? c.line : ""}</td><td>{i === 0 ? <b>{c.code}</b> : ""}</td><td>{f.header}</td>
                    <td className="small muted">{show(f.old)}</td><td className="small">{show(f.new)}</td></tr>)))}
                {p.archived.map((a: any) => <tr key={"x" + a.code}><td>{a.line}</td><td><b>{a.code}</b></td><td><span className="badge b-warning">Archived</span></td><td colSpan={2}></td></tr>)}
              </tbody>
            </table>
          ) : <p className="muted">No changes: the file matches what is saved.</p>}
          <div className="row" style={{ marginTop: 12 }}>
            <button className="primary" disabled={p.problems.length > 0 || p.total_changes === 0 || commit.isPending} onClick={() => commit.mutate()}>
              Save {p.total_changes} change{p.total_changes === 1 ? "" : "s"}</button>
            <span className="small muted">You will be asked for one reason; it is recorded on every change.</span>
          </div>
        </div>
      )}
      {done?.committed && (
        <div className="alert ok">Saved {done.total_changes} changes. Import ID <code>{done.import_id.slice(0, 8)}</code>: every change in the History (audit) page carries it.</div>
      )}
    </>
  );
}
