import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, fmt } from "../api";
import { useAuth } from "../auth";
import { useEngagement } from "../hooks";
import { Badge, ErrorBox, Info } from "../components/ui";
import { JourneyMap, NextStepCard } from "../components/Journey";
import { nextStep } from "../journey";


export default function Dashboard() {
  const { eid, data } = useEngagement();
  const { has, me } = useAuth();
  const qc = useQueryClient();
  const d = useQuery({ queryKey: ["dashboard", eid], queryFn: () => api(`/engagements/${eid}/dashboard`) });
  const status = useMutation({
    mutationFn: (s: string) => api(`/engagements/${eid}/status`, { body: { status: s } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["engagement", eid] }),
  });
  if (!data || !d.data) return <p className="muted">Loading…</p>;
  const e = data.engagement;
  const statuses: Record<number, string> = {};
  d.data.steps.forEach((s: any) => (statuses[s.step_no] = s.status));
  const bankOnly = !!me && me.roles.every((r) => r.role.startsWith("bank_"));
  const next = nextStep(statuses, bankOnly);
  const lr = d.data.last_run;
  return (
    <>
      <div className="topbar">
        <div>
          <h1>{data.tenant.name}: {e.name}</h1>
          <p className="muted">{e.code} · FY {e.financial_year} · library {data.library_version.code} <Info term="library" /> · status <Badge v={e.status} /> <Info term="engagement" /></p>
        </div>
        {has("lead_reviewer", "admin") && (
          <select style={{ width: 200 }} value={e.status} onChange={(ev) => status.mutate(ev.target.value)}>
            {["Setup", "In progress", "In review", "Validated", "Locked"].map((s) => <option key={s}>{s}</option>)}
          </select>
        )}
      </div>
      <ErrorBox error={status.error} />
      <NextStepCard eid={eid} step={next} />
      <div className="grid g4">
        <div className="kpi"><div className="v">{d.data.open_requests}</div><div className="l">Open information requests</div></div>
        <div className="kpi"><div className="v" style={{ color: d.data.check_errors ? "var(--high)" : undefined }}>{d.data.check_errors}</div><div className="l">Quality-check errors · {d.data.check_warnings} warnings</div></div>
        <div className="kpi"><div className="v">{lr ? `#${lr.run_no}` : "–"}</div><div className="l">Last run {lr ? fmt.dt(lr.created_at) : "(none yet)"}{lr?.stale && <span className="badge b-warning" style={{ marginLeft: 6 }}>inputs changed since</span>}</div></div>
        <div className="kpi"><div className="v">
          {lr?.ratings ? <><span style={{ color: "var(--high)" }}>{lr.ratings.High}</span> / <span style={{ color: "var(--medium)" }}>{lr.ratings.Medium}</span> / <span style={{ color: "var(--low)" }}>{lr.ratings.Low}</span></> : "–"}
        </div><div className="l">High / Medium / Low rows (last run)</div></div>
      </div>
      <h2>The journey <Info term="step_status" /></h2>
      <p className="muted small">Five phases from A to Z. Click a step to open it. Each step moves To do → In review → Done; done steps are read-only until a lead reviewer reopens them.</p>
      <JourneyMap eid={eid} statuses={statuses} bankOnly={bankOnly} nextNo={next?.n} />
      {lr?.funnel && (<><h2>Funnel (last run) <Info label="Funnel" text="How many topics survived each layer, from the full universe down to the scoring rows. Click a number to see the details." /></h2>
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
