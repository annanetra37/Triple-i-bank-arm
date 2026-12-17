import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";
import { useAuth } from "../auth";
import { JourneyStep, PHASES, phaseOfStep, stepByNo, stepHref, visibleSteps } from "../journey";
import { ErrorBox, Info } from "./ui";

type Statuses = Record<number, string>;

const STATUS_WORD: Record<string, string> = { Draft: "To do", "In review": "In review", Approved: "Done" };
const statusClass = (s?: string) => (s === "Approved" ? "done" : s === "In review" ? "review" : "todo");

function useStepMove(eid: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ n, to }: { n: number; to: string }) => api(`/engagements/${eid}/steps/${n}`, { body: { to } }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["dashboard", eid] });
      qc.invalidateQueries({ queryKey: ["engagement", eid] });
    },
  });
}

/** Compact progress bar across the top of every engagement page: five phases, one dot per step. */
export function JourneyBar({ eid, statuses, current, bankOnly }: { eid: string; statuses: Statuses; current: number[]; bankOnly: boolean }) {
  const nav = useNavigate();
  const visible = visibleSteps(bankOnly).map((s) => s.n);
  const live = visibleSteps(bankOnly).filter((s) => !s.planned).map((s) => s.n);
  const done = live.filter((n) => statuses[n] === "Approved").length;
  return (
    <nav className="jbar" aria-label="Your journey">
      <div className="jbar-head">
        <span className="eyebrow">Your journey</span>
        <span className="jbar-count">{done} of {live.length} steps done</span>
        <a className="jbar-map" href={`/guide.html#step-${current[0] ?? 0}`} target="_blank" rel="noreferrer">Open the map ↗</a>
      </div>
      <ol className="jbar-phases">
        {PHASES.map((p) => {
          const steps = p.steps.filter((n) => visible.includes(n));
          if (!steps.length) return null;
          const here = steps.some((n) => current.includes(n));
          return (
            <li key={p.key} className={here ? "here" : ""}>
              <span className="jbar-phase">{p.name}</span>
              <span className="jbar-dots">
                {steps.map((n) => {
                  const s = stepByNo(n)!;
                  const href = stepHref(eid, s);
                  const cls = `jdot ${statusClass(statuses[n])}${current.includes(n) ? " current" : ""}${s.planned ? " planned" : ""}`;
                  const label = `Step ${n}: ${s.title} · ${s.planned ? "coming soon" : STATUS_WORD[statuses[n]] || "To do"}`;
                  return (
                    <button key={n} className={cls} title={label} aria-label={label} aria-current={current.includes(n) ? "step" : undefined}
                      disabled={!href} onClick={() => href && nav(href)}>
                      {statuses[n] === "Approved" ? "✓" : n}
                    </button>
                  );
                })}
              </span>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

/** "What is this step?" card at the top of each step page. Open the first time, then remembers. */
export function StepGuide({ stepNos, statuses }: { stepNos: number[]; statuses: Statuses }) {
  const s = stepByNo(stepNos[0]);
  const key = `emt_guide_closed_${stepNos[0]}`;
  const [open, setOpen] = useState(() => localStorage.getItem(key) !== "1");
  if (!s) return null;
  const toggle = () => { localStorage.setItem(key, open ? "1" : "0"); setOpen(!open); };
  const ph = phaseOfStep(s.n);
  const also = stepNos.slice(1).map((n) => stepByNo(n)!).filter(Boolean);
  const st = statuses[s.n];
  return (
    <section className={`stepguide ${open ? "open" : ""}`} aria-label={`About step ${s.n}`}>
      <div className="sg-head">
        <div className="sg-num" aria-hidden>{s.n}</div>
        <div className="sg-title">
          <div className="eyebrow">Step {s.n} · {ph?.name} phase <span className={`sg-status ${statusClass(st)}`}>{STATUS_WORD[st] || "To do"}</span><Info term="step_status" /></div>
          <h2>{s.title}</h2>
          <p>{s.plain}</p>
          {also.length > 0 && <p className="small muted">This page also covers {also.map((a) => `step ${a.n} (${a.title})`).join(", ")}.</p>}
        </div>
        <button className="sg-toggle" onClick={toggle} aria-expanded={open}>{open ? "Hide help" : "How to do this step"}</button>
      </div>
      {open && (
        <div className="sg-body">
          <div className="sg-col">
            <h4>Why it matters</h4>
            <p>{s.why}</p>
            {s.need.length > 0 && (<><h4>You will need</h4><ul>{s.need.map((x) => <li key={x}>{x}</li>)}</ul></>)}
          </div>
          <div className="sg-col wide">
            <h4>Do this</h4>
            <ol className="sg-how">{s.how.map((x) => <li key={x}>{x}</li>)}</ol>
            {s.note && <div className="sg-note"><b>Good to know:</b> {s.note}</div>}
          </div>
          <div className="sg-col">
            <h4>You are done when</h4>
            <p className="sg-done">{s.done}</p>
            <p className="small muted">Then send the step to review at the bottom of this page. A lead reviewer approves it.</p>
            <a href={`/guide.html#step-${s.n}`} target="_blank" rel="noreferrer">See this step on the map ↗</a>
          </div>
        </div>
      )}
    </section>
  );
}

/** Bottom of each step page: finish this step, or move to the previous / next one. */
export function StepFooter({ eid, stepNos, statuses, bankOnly }: { eid: string; stepNos: number[]; statuses: Statuses; bankOnly: boolean }) {
  const { has } = useAuth();
  const loc = useLocation();
  const move = useStepMove(eid);
  const route = visibleSteps(bankOnly).filter((s) => s.route && !s.planned);
  const here = stepByNo(stepNos[0]);
  if (!here) return null;
  const i = route.findIndex((s) => s.n === here.n);
  // skip neighbours that land on this same page (e.g. steps 3 and 4 share the screening page)
  const samePage = (s: JourneyStep) => stepHref(eid, s) === loc.pathname + loc.search;
  let pi = i - 1; while (pi >= 0 && samePage(route[pi])) pi--;
  let ni = i + 1; while (ni < route.length && samePage(route[ni])) ni++;
  const prev = route[pi], next = route[ni];
  const st = statuses[here.n];
  return (
    <div className="stepfoot">
      <ErrorBox error={move.error} />
      <div className="sf-finish">
        <div>
          <b>Finished step {here.n}?</b>{" "}
          <span className="muted">
            {st === "Approved" ? "This step is approved and read-only. A lead reviewer can reopen it with a reason."
              : st === "In review" ? "It is waiting for a lead reviewer."
              : here.done}
          </span>
        </div>
        <div className="row">
          {st === "Draft" && has("consultant", "lead_reviewer") && <button className="primary" disabled={move.isPending} onClick={() => move.mutate({ n: here.n, to: "In review" })}>Send step {here.n} to review</button>}
          {st === "In review" && has("lead_reviewer") && <button className="primary" disabled={move.isPending} onClick={() => move.mutate({ n: here.n, to: "Approved" })}>Approve step {here.n}</button>}
        </div>
      </div>
      <div className="sf-nav">
        {prev ? <Link className="sf-link" to={stepHref(eid, prev)!}><small>← Previous</small>Step {prev.n} · {prev.title}</Link> : <span />}
        {next ? <Link className="sf-link next" to={stepHref(eid, next)!}><small>Next →</small>Step {next.n} · {next.title}</Link> : <span />}
      </div>
    </div>
  );
}

/** Big "do this next" card on the dashboard. */
export function NextStepCard({ eid, step }: { eid: string; step: JourneyStep | null }) {
  if (!step) return (
    <div className="nextcard"><div><div className="eyebrow light">All steps done</div><h2>Every available step is approved.</h2><p>Export the client workbook, or lock the engagement when the year is closed.</p></div></div>
  );
  const href = stepHref(eid, step);
  return (
    <div className="nextcard">
      <div>
        <div className="eyebrow light">Your next step · {phaseOfStep(step.n)?.name} phase</div>
        <h2>Step {step.n}: {step.title}</h2>
        <p>{step.plain}</p>
      </div>
      <div className="nc-actions">
        {href && <Link className="btn primary inverse" to={href}>Start step {step.n} →</Link>}
        <a className="btn ghost" href={`/guide.html#step-${step.n}`} target="_blank" rel="noreferrer">How it works ↗</a>
      </div>
    </div>
  );
}

/** The dashboard's journey map: five phases side by side, every step with its status and actions. */
export function JourneyMap({ eid, statuses, bankOnly, nextNo }: { eid: string; statuses: Statuses; bankOnly: boolean; nextNo?: number }) {
  const { has } = useAuth();
  const move = useStepMove(eid);
  const visible = visibleSteps(bankOnly).map((s) => s.n);
  return (
    <>
      <ErrorBox error={move.error} />
      <div className="jmap">
        {PHASES.map((p, pi) => {
          const steps = p.steps.filter((n) => visible.includes(n));
          if (!steps.length) return null;
          return (
            <section key={p.key} className="jlane">
              <header><span className="jl-n">{pi + 1}</span><div><b>{p.name}</b><small>{p.goal}</small></div></header>
              {steps.map((n) => {
                const s = stepByNo(n)!;
                const st = statuses[n];
                const href = stepHref(eid, s);
                return (
                  <article key={n} className={`jstep ${statusClass(st)}${n === nextNo ? " next" : ""}${s.planned ? " planned" : ""}`}>
                    {n === nextNo && <span className="you">You are here</span>}
                    <div className="js-top"><span className="js-n">{st === "Approved" ? "✓" : n}</span>
                      {s.planned ? <span className="badge">Coming soon</span> : <span className={`sg-status ${statusClass(st)}`}>{STATUS_WORD[st] || "To do"}</span>}
                    </div>
                    {href ? <Link to={href} className="js-title">{s.title}</Link> : <span className="js-title">{s.title}</span>}
                    {!s.planned && (
                      <div className="js-actions">
                        {st === "Draft" && has("consultant", "lead_reviewer") && <button className="link" onClick={() => move.mutate({ n, to: "In review" })}>Send to review</button>}
                        {st === "In review" && has("lead_reviewer") && <button className="link" onClick={() => move.mutate({ n, to: "Approved" })}>Approve</button>}
                        {st && st !== "Draft" && has("lead_reviewer", "consultant") && <button className="link" onClick={() => move.mutate({ n, to: "Draft" })}>Reopen</button>}
                      </div>
                    )}
                  </article>
                );
              })}
            </section>
          );
        })}
      </div>
    </>
  );
}
