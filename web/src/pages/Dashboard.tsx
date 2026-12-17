import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, fmt } from "../api";
import { useAuth } from "../auth";
import { useEngagement } from "../hooks";
import { Badge, ErrorBox } from "../components/ui";

const STEP_LINKS: Record<number, string> = { 0: "profile", 1: "documents", 2: "loanbook", 3: "topics", 4: "topics", 5: "topics", 6: "peers", 7: "grouping", 8: "scoring", 9: "results", 10: "results", 13: "exports" };

export default function Dashboard() {
  const { eid, data } = useEngagement();
  const { has } = useAuth();
  const qc = useQueryClient();
  const d = useQuery({ queryKey: ["dashboard", eid], queryFn: () => api(`/engagements/${eid}/dashboard`) });
  const move = useMutation({
    mutationFn: ({ n, to }: { n: number; to: string }) => api(`/engagements/${eid}/steps/${n}`, { body: { to } }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["dashboard", eid] }); qc.invalidateQueries({ queryKey: ["engagement", eid] }); },
  });
  const status = useMutation({
    mutationFn: (s: string) => api(`/engagements/${eid}/status`, { body: { status: s } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["engagement", eid] }),
  });
  if (!data || !d.data) return <p className="muted">Loading…</p>;
  const e = data.engagement;
  const lr = d.data.last_run;
  return (
    <>
      <div className="topbar">
        <div>
          <h1>{data.tenant.name}: {e.name}</h1>
          <p className="muted">{e.code} · FY {e.financial_year} · library {data.library_version.code} · status <Badge v={e.status} /></p>
        </div>
        {has("lead_reviewer", "admin") && (
          <select style={{ width: 200 }} value={e.status} onChange={(ev) => status.mutate(ev.target.value)}>
            {["Setup", "In progress", "In review", "Validated", "Locked"].map((s) => <option key={s}>{s}</option>)}
          </select>
        )}
      </div>
      <ErrorBox error={move.error || status.error} />
      <div className="grid g4">
        <div className="kpi"><div className="v">{d.data.open_requests}</div><div className="l">Open information requests</div></div>
        <div className="kpi"><div className="v" style={{ color: d.data.check_errors ? "var(--high)" : undefined }}>{d.data.check_errors}</div><div className="l">Quality-check errors · {d.data.check_warnings} warnings</div></div>
        <div className="kpi"><div className="v">{lr ? `#${lr.run_no}` : "–"}</div><div className="l">Last run {lr ? fmt.dt(lr.created_at) : "(none yet)"}{lr?.stale && <span className="badge b-warning" style={{ marginLeft: 6 }}>inputs changed since</span>}</div></div>
        <div className="kpi"><div className="v">
          {lr?.ratings ? <><span style={{ color: "var(--high)" }}>{lr.ratings.High}</span> / <span style={{ color: "var(--medium)" }}>{lr.ratings.Medium}</span> / <span style={{ color: "var(--low)" }}>{lr.ratings.Low}</span></> : "–"}
        </div><div className="l">High / Medium / Low rows (last run)</div></div>
      </div>
      <h2>Steps</h2>
      <p className="muted small">Each step moves Draft → In review → Approved. Approving makes that step's records read-only; reopening needs a reason and is recorded.</p>
      <div className="steps">
        {d.data.steps.map((s: any) => (
          <div key={s.step_no} className={`step ${s.status}`}>
            <div className="n">Step {s.step_no}</div>
            <div style={{ minHeight: 34 }}>{STEP_LINKS[s.step_no] ? <Link to={`/e/${eid}/${STEP_LINKS[s.step_no]}`}>{s.name}</Link> : s.name}</div>
            <div style={{ margin: "4px 0" }}><Badge v={s.status} /></div>
            <div className="row" style={{ gap: 4 }}>
              {s.status === "Draft" && has("consultant", "lead_reviewer") && <button className="link" onClick={() => move.mutate({ n: s.step_no, to: "In review" })}>Send to review</button>}
              {s.status === "In review" && has("lead_reviewer") && <button className="link" onClick={() => move.mutate({ n: s.step_no, to: "Approved" })}>Approve</button>}
              {s.status !== "Draft" && has("lead_reviewer", "consultant") && <button className="link" onClick={() => move.mutate({ n: s.step_no, to: "Draft" })}>Reopen</button>}
            </div>
          </div>
        ))}
      </div>
      {lr?.funnel && (<><h2>Funnel (last run)</h2>
        <div className="funnel">
          {[["universe", "Universe"], ["layer1_pass", "Pass Layer 1"], ["layer2_keep", "Keep (L2)"], ["layer2_tentative", "Tentative (L2)"], ["layer3_lead", "Lead after L3"], ["candidates", "Candidates"], ["rows", "Scoring rows"]].map(([k, l]) => (
            <Link key={k} to={`/e/${eid}/results`} className="st" style={{ textDecoration: "none" }}><div className="v">{lr.funnel[k]}</div><div className="l">{l}</div></Link>
          ))}
        </div></>)}
      <h2>Team</h2>
      <p>{data.members.map((m: any) => m.name).join(", ") || "–"}</p>
    </>
  );
}
