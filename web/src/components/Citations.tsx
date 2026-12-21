import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, fmt } from "../api";
import { ErrorBox } from "./ui";

/** Citations for one field: a document version + page, or a loan-book cell (US-5.6, US-6.9). */
export function Citations({ eid, objectType, objectId, field, readOnly }: {
  eid: string; objectType: string; objectId: string; field: string; readOnly?: boolean;
}) {
  const qc = useQueryClient();
  const cites = useQuery({ queryKey: ["citations", objectId], queryFn: () => api<any[]>(`/engagements/${eid}/citations?object_id=${objectId}`) });
  const [open, setOpen] = useState<"" | "document" | "dataset">("");
  const docs = useQuery({ queryKey: ["documents", eid, "all"], queryFn: () => api<any[]>(`/engagements/${eid}/documents`), enabled: open === "document" });
  const cells = useQuery({ queryKey: ["dataset-cells", eid], queryFn: () => api<any>(`/engagements/${eid}/dataset-cells`), enabled: open === "dataset" });
  const [vid, setVid] = useState("");
  const [page, setPage] = useState("");
  const [quote, setQuote] = useState("");
  const [table, setTable] = useState("");
  const [cell, setCell] = useState("");
  const reset = () => { setOpen(""); setVid(""); setPage(""); setQuote(""); setTable(""); setCell(""); };
  const refresh = () => { qc.invalidateQueries({ queryKey: ["citations", objectId] }); qc.invalidateQueries({ queryKey: ["topics", eid] }); };
  const add = useMutation({
    mutationFn: () => api(`/engagements/${eid}/citations`, {
      body: open === "dataset"
        ? { object_type: objectType, object_id: objectId, field, loan_dataset_id: cells.data?.dataset?.id, dataset_table: table, dataset_cell: cell, quote }
        : { object_type: objectType, object_id: objectId, field, document_version_id: vid, page, quote },
    }),
    onSuccess: () => { reset(); refresh(); },
  });
  const del = useMutation({ mutationFn: (id: string) => api(`/citations/${id}`, { method: "DELETE" }), onSuccess: refresh });
  const mine = (cites.data || []).filter((c) => c.field === field);
  const versions = (docs.data || []).flatMap((d) => d.versions
    .filter((v: any) => ["clean", "not_scanned", undefined].includes(v.scan_status))
    .map((v: any) => ({ ...v, label: `${d.code} ${d.title} · v${v.version_no} (${v.filename})` })));
  const tableNames = Object.keys(cells.data?.tables || {});
  const tableCells: any[] = (cells.data?.tables || {})[table] || [];
  return (
    <div className="small">
      {mine.map((c) => (
        <div key={c.id} className="row" style={{ marginBottom: 4 }}>
          {c.kind === "dataset"
            ? <span>📊 {c.document_code} · {c.dataset_table?.replace(/_/g, " ")} · {c.dataset_cell} = <b>{fmtCell(c.value, c.dataset_cell)}</b>{c.quote ? ` “${c.quote}”` : ""}</span>
            : <span>📄 {c.document_code} v{c.version_no}, p.{c.page || "–"}{c.quote ? ` “${c.quote}”` : ""}</span>}
          {c.newer_version_available && <span className="badge b-warning" title="A newer version exists; this citation still points to the one it cites">newer version available</span>}
          {!readOnly && <button className="link" onClick={() => del.mutate(c.id)}>remove</button>}
        </div>
      ))}
      {mine.length === 0 && <span className="muted">No citation. </span>}
      {!readOnly && !open && <>
        <button className="link" onClick={() => setOpen("document")}>+ cite a document</button>{" "}
        <button className="link" onClick={() => setOpen("dataset")}>+ cite the loan book</button>
      </>}
      {open && (
        <div className="card" style={{ marginTop: 6 }}>
          <ErrorBox error={add.error} />
          {open === "document" ? (
            <>
              {docs.isSuccess && versions.length === 0 && <p className="muted">No uploaded files yet. Upload evidence in Documents first.</p>}
              <div className="field"><label>Document version</label>
                <select value={vid} onChange={(e) => setVid(e.target.value)}>
                  <option value="">Choose…</option>
                  {versions.map((v) => <option key={v.id} value={v.id}>{v.label}</option>)}
                </select></div>
              <div className="grid g2">
                <div className="field"><label>Page</label><input value={page} onChange={(e) => setPage(e.target.value)} /></div>
                <div className="field"><label>Quote or note (optional)</label><input value={quote} onChange={(e) => setQuote(e.target.value)} /></div>
              </div>
            </>
          ) : (
            <>
              {cells.isSuccess && !cells.data.dataset && <p className="muted">No loan book uploaded yet. Upload it in step 2 (Loan book) first.</p>}
              {cells.data?.dataset && <p className="muted">From loan book v{cells.data.dataset.version_no} ({cells.data.dataset.filename}). The citation keeps pointing to this version.</p>}
              <div className="grid g2">
                <div className="field"><label>Table</label>
                  <select value={table} onChange={(e) => { setTable(e.target.value); setCell(""); }}>
                    <option value="">Choose…</option>{tableNames.map((t) => <option key={t} value={t}>{t.replace(/_/g, " ")}</option>)}
                  </select></div>
                <div className="field"><label>Cell</label>
                  <select value={cell} onChange={(e) => setCell(e.target.value)} disabled={!table}>
                    <option value="">Choose…</option>{tableCells.map((c) => <option key={c.cell} value={c.cell}>{c.cell} = {fmtCell(c.value, c.cell)}</option>)}
                  </select></div>
              </div>
              <div className="field"><label>Note (optional)</label><input value={quote} onChange={(e) => setQuote(e.target.value)} /></div>
            </>
          )}
          <div className="row">
            <button className="primary" disabled={open === "document" ? !vid : !(table && cell)} onClick={() => add.mutate()}>Add citation</button>
            <button onClick={reset}>Cancel</button>
          </div>
        </div>
      )}
    </div>
  );
}

function fmtCell(v: any, cell?: string) {
  if (typeof v !== "number") return String(v ?? "–");
  if (cell?.endsWith("share") || (v > 0 && v < 1)) return `${(v * 100).toFixed(1)}%`;
  return fmt.amd(v);
}
