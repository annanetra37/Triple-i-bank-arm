import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, fmt } from "../api";
import { ErrorBox, Info } from "./ui";

/** Funding sources (US-6.5): register each funding line, tag it and allocate it to one opportunity row. */
export default function Funding({ eid, readOnly }: { eid: string; readOnly: boolean }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["funding", eid], queryFn: () => api<any>(`/engagements/${eid}/funding-sources`) });
  const done = () => { qc.invalidateQueries({ queryKey: ["funding", eid] }); qc.invalidateQueries({ queryKey: ["rows", eid] }); };
  const [form, setForm] = useState({ code: "", name: "", tag: "Green", amount: "" });
  const add = useMutation({
    mutationFn: () => api(`/engagements/${eid}/funding-sources`, { body: { ...form, amount: form.amount ? Number(form.amount) : null } }),
    onSuccess: () => { setForm({ code: "", name: "", tag: "Green", amount: "" }); done(); },
  });
  const fromBook = useMutation({ mutationFn: () => api(`/engagements/${eid}/funding-sources/from-loan-book`, { method: "POST" }), onSuccess: done });
  const patch = useMutation({ mutationFn: ({ id, body }: any) => api(`/funding-sources/${id}`, { method: "PATCH", body }), onSuccess: done });
  const d = q.data;
  return (
    <div className="card">
      <h3>Funding sources <Info label="Funding sources" text="Each funding line (for example an IFI green credit line) is tagged Green, MSME or Other and allocated to exactly one opportunity row in Scoring (step 8). One line can never be counted twice: check Q12." /></h3>
      <ErrorBox error={q.error || add.error || fromBook.error || patch.error} />
      {d && (
        <>
          {d.sources.length === 0 && <p className="muted small">No funding sources yet. Read them from the loan book's funding column, or add them by hand.</p>}
          {d.sources.length > 0 && (
            <table>
              <thead><tr><th>Code</th><th>Name</th><th>Tag</th><th className="num">Amount</th><th>Allocated to opportunity row</th></tr></thead>
              <tbody>
                {d.sources.map((s: any) => (
                  <tr key={s.id}>
                    <td><b>{s.code}</b></td><td>{s.name}</td>
                    <td><select disabled={readOnly} value={s.tag} onChange={(e) => patch.mutate({ id: s.id, body: { tag: e.target.value, row_version: s.row_version } })}>
                      {d.tags.map((t: string) => <option key={t}>{t}</option>)}</select></td>
                    <td className="num">{s.amount != null ? fmt.amd(s.amount) + " AMD" : "–"}</td>
                    <td><select disabled={readOnly} value={s.allocated_row_id || ""} onChange={(e) => patch.mutate({ id: s.id, body: { allocated_row_id: e.target.value || null, row_version: s.row_version } })}>
                      <option value="">Not allocated</option>
                      {d.opportunity_rows.map((r: any) => <option key={r.id} value={r.id}>{r.code} {r.name}</option>)}</select></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {!readOnly && (
            <div className="row" style={{ gap: 8, flexWrap: "wrap", marginTop: 12, alignItems: "flex-end" }}>
              <button onClick={() => fromBook.mutate()} disabled={fromBook.isPending}>Read from loan book</button>
              <span className="muted small">or add one:</span>
              <input placeholder="Code (F01)" style={{ width: 100 }} value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} />
              <input placeholder="Name" style={{ width: 260 }} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
              <select style={{ width: 120 }} value={form.tag} onChange={(e) => setForm({ ...form, tag: e.target.value })}>{d.tags.map((t: string) => <option key={t}>{t}</option>)}</select>
              <input placeholder="Amount" type="number" style={{ width: 140 }} value={form.amount} onChange={(e) => setForm({ ...form, amount: e.target.value })} />
              <button className="primary" disabled={!form.code || !form.name || add.isPending} onClick={() => add.mutate()}>Add</button>
            </div>
          )}
          {fromBook.data && <p className="small muted">{(fromBook.data as any).added} new funding sources read from the loan book.</p>}
        </>
      )}
    </div>
  );
}
