import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";
import { useAuth } from "../auth";
import { stepByNo, stepHref } from "../journey";
import { Badge, ErrorBox, Info, Modal } from "../components/ui";

export default function Home() {
  const { has, me } = useAuth();
  const loc = useLocation();
  const pickFor = (loc.state as any)?.pickFor as number | undefined;
  const [tourHint] = useState(() => !!me && !localStorage.getItem(`emt_hide_start_${me.id}`));
  const [showStart, setShowStart] = useState(tourHint);
  const qc = useQueryClient();
  const nav = useNavigate();
  const engs = useQuery({ queryKey: ["engagements"], queryFn: () => api<any[]>("/engagements") });
  const [open, setOpen] = useState(false);
  const target = (id: string) => {
    const st = pickFor !== undefined ? stepByNo(pickFor) : undefined;
    return (st && stepHref(id, st)) || `/e/${id}`;
  };
  const demo = (engs.data || []).find((e) => e.tenant_code === "DEMO" || /demo/i.test(e.tenant_name || ""));
  return (
    <>
      <div className="topbar">
        <div><h1>Engagements <Info term="engagement" /></h1><p className="muted">One workspace per bank per financial year. Open one to see its journey and your next step.</p></div>
        {has("admin", "lead_reviewer") && <button className="primary" onClick={() => setOpen(true)}>New engagement</button>}
      </div>
      {pickFor !== undefined && <div className="alert info">Choose an engagement below to open step {pickFor} in it.</div>}
      {showStart && (
        <section className="starthere" aria-label="Start here">
          <div className="sh-head">
            <div><div className="eyebrow">New here? Start here</div><h2>Three ways to find your feet</h2></div>
            <button className="link" onClick={() => { localStorage.setItem(`emt_hide_start_${me!.id}`, "1"); setShowStart(false); }}>Hide</button>
          </div>
          <div className="sh-cards">
            <div className="sh-card"><span className="sh-n">1</span><b>Take the one-minute tour</b><p>What the toolkit does, the five phases and how the help works.</p><span className="muted small">Menu → Take the tour</span></div>
            <a className="sh-card" href="/guide.html" target="_blank" rel="noreferrer"><span className="sh-n">2</span><b>Open the guide map ↗</b><p>All 14 steps from A to Z, with calculators, how-tos and a glossary.</p></a>
            {demo ? <Link className="sh-card" to={`/e/${demo.id}`}><span className="sh-n">3</span><b>Practise on the Demo Bank</b><p>Sample data: follow “Your next step” and try anything. Nothing here is real.</p></Link>
              : <div className="sh-card"><span className="sh-n">3</span><b>Open an engagement</b><p>Click one below. Its dashboard shows your next step.</p></div>}
          </div>
        </section>
      )}
      <ErrorBox error={engs.error} />
      <div className="tablewrap">
        <table>
          <thead><tr><th>Code</th><th>Bank</th><th>Name</th><th>Year</th><th>Status</th><th>Created</th></tr></thead>
          <tbody>
            {(engs.data || []).map((e) => (
              <tr key={e.id} className="click" onClick={() => nav(target(e.id))}>
                <td><Link to={target(e.id)}>{e.code}</Link></td><td>{e.tenant_name}</td><td>{e.name}</td>
                <td>{e.financial_year}</td><td><Badge v={e.status} /></td><td>{new Date(e.created_at).toLocaleDateString()}</td>
              </tr>
            ))}
            {engs.data?.length === 0 && <tr><td colSpan={6} className="muted">No engagements you can see yet.</td></tr>}
          </tbody>
        </table>
      </div>
      {open && <NewEngagement onClose={() => setOpen(false)} onDone={(id) => { qc.invalidateQueries({ queryKey: ["engagements"] }); nav(`/e/${id}`); }} />}
    </>
  );
}

function NewEngagement({ onClose, onDone }: { onClose: () => void; onDone: (id: string) => void }) {
  const tenants = useQuery({ queryKey: ["tenants"], queryFn: () => api<any[]>("/admin/tenants") });
  const libs = useQuery({ queryKey: ["libs"], queryFn: () => api<any[]>("/library/versions") });
  const people = useQuery({ queryKey: ["directory"], queryFn: () => api<any[]>("/admin/directory") });
  const [f, setF] = useState<any>({ financial_year: new Date().getFullYear(), member_ids: [] });
  const m = useMutation({ mutationFn: () => api("/engagements", { body: f }), onSuccess: (r: any) => onDone(r.id) });
  const published = (libs.data || []).filter((l) => l.status === "Published");
  const team = (people.data || []).filter((u) => u.roles.some((r: string) => ["consultant", "lead_reviewer"].includes(r)));
  return (
    <Modal title="New engagement" onClose={onClose}>
      <ErrorBox error={m.error} />
      <div className="field"><label>Bank</label>
        <select value={f.tenant_id || ""} onChange={(e) => setF({ ...f, tenant_id: e.target.value })}>
          <option value="">Choose…</option>{(tenants.data || []).map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
        </select></div>
      <div className="field"><label>Name</label><input value={f.name || ""} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="IFRS S1/S2 materiality 2026" /></div>
      <div className="grid g2">
        <div className="field"><label>Financial year</label><input type="number" value={f.financial_year} onChange={(e) => setF({ ...f, financial_year: +e.target.value })} /></div>
        <div className="field"><label>Library version (pinned)</label>
          <select value={f.library_version_id || ""} onChange={(e) => setF({ ...f, library_version_id: e.target.value })}>
            <option value="">Choose…</option>{published.map((l) => <option key={l.id} value={l.id}>{l.code}</option>)}
          </select></div>
      </div>
      <div className="field"><label>Team (consultants and reviewers)</label>
        {team.map((u) => (
          <label key={u.id} className="row" style={{ fontWeight: 400, color: "inherit" }}>
            <input type="checkbox" style={{ width: "auto" }} checked={f.member_ids.includes(u.id)}
              onChange={(e) => setF({ ...f, member_ids: e.target.checked ? [...f.member_ids, u.id] : f.member_ids.filter((x: string) => x !== u.id) })} />
            {u.name} <span className="muted small">{u.email}</span>
          </label>
        ))}
      </div>
      <p className="small muted">Creating an engagement sets up steps 0–13, one assessment row per library topic and the standard request list.</p>
      <div className="row" style={{ justifyContent: "flex-end" }}>
        <button onClick={onClose}>Cancel</button>
        <button className="primary" disabled={!f.tenant_id || !f.name || !f.library_version_id || m.isPending} onClick={() => m.mutate()}>Create</button>
      </div>
    </Modal>
  );
}
