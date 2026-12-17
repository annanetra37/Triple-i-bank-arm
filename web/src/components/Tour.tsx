import { useEffect, useRef, useState } from "react";
import { PHASES } from "../journey";
import { ROLE_LABELS, useAuth } from "../auth";
import { Mark } from "./Brand";

const ROLE_INTRO: Record<string, string> = {
  admin: "You set up banks and user accounts, and can see every engagement.",
  library_admin: "You maintain the shared library: topics, peers and method parameters.",
  lead_reviewer: "You create engagements, approve steps, release results to the bank and export client files.",
  consultant: "You do the assessment work, step by step, in the engagements you belong to.",
  bank_coordinator: "You answer the information requests for your bank and upload documents. You see results once they are released.",
  bank_risk_owner: "You see your bank's requests and, once released, its results.",
  auditor: "You can read everything and see who changed what, but you cannot change anything.",
};

export const tourKey = (uid: string) => `emt_tour_done_${uid}`;

export function Tour({ onClose }: { onClose: () => void }) {
  const { me } = useAuth();
  const [i, setI] = useState(0);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => { ref.current?.focus(); }, [i]);
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
      if (e.key === "ArrowRight") setI((x) => Math.min(x + 1, slides.length - 1));
      if (e.key === "ArrowLeft") setI((x) => Math.max(x - 1, 0));
    };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  });
  const roles = me?.roles.map((r) => r.role) || [];
  const slides = [
    {
      title: "Welcome to the ESG Materiality Toolkit",
      body: (
        <>
          <p>This toolkit takes you from a bank's documents to a defensible IFRS S1/S2 materiality result, one step at a time.</p>
          <p>You do not need to know the method yet. Every step tells you what it is, why it matters, what you need and when you are done.</p>
          <p className="muted small">This short tour takes about a minute. You can reopen it any time from the menu: <b>Take the tour</b>.</p>
        </>
      ),
    },
    {
      title: "The journey: five phases, A to Z",
      body: (
        <ol className="tour-phases">
          {PHASES.map((p, k) => (
            <li key={p.key}><span>{k + 1}</span><div><b>{p.name}</b><small>{p.goal}</small></div></li>
          ))}
        </ol>
      ),
    },
    {
      title: "You are never lost",
      body: (
        <ul className="tour-list">
          <li><span className="tl-ico jdot current">4</span><div><b>The journey bar</b> at the top of every engagement page shows where you are. Click any dot to jump to that step.</div></li>
          <li><span className="tl-ico">?</span><div><b>The step card</b> opens each step: why it matters, what you need, what to do and when you are done.</div></li>
          <li><span className="tl-ico info static">i</span><div><b>Info points</b> next to fields explain every term in plain words. Click them.</div></li>
          <li><span className="tl-ico">→</span><div><b>Next step</b> at the bottom of each page takes you forward. The dashboard always shows <b>Your next step</b>.</div></li>
          <li><span className="tl-ico">⌖</span><div><b>The guide</b> is the full map, with calculators and how-tos. It opens in a new tab.</div></li>
        </ul>
      ),
    },
    {
      title: "You cannot break anything",
      body: (
        <ul className="tour-list">
          <li><span className="tl-ico">↺</span><div><b>Nothing is deleted.</b> Records are archived and old versions are kept.</div></li>
          <li><span className="tl-ico">✎</span><div><b>Every change is recorded:</b> who, when, old and new value.</div></li>
          <li><span className="tl-ico">?</span><div><b>Changing a judgement asks for a reason</b>, so anyone can follow your thinking later.</div></li>
          <li><span className="tl-ico">✓</span><div><b>Approved steps are locked.</b> A lead reviewer can reopen them, with a reason.</div></li>
        </ul>
      ),
    },
    {
      title: "Your role",
      body: (
        <>
          {roles.length ? roles.map((r) => <p key={r}><b>{ROLE_LABELS[r]}:</b> {ROLE_INTRO[r]}</p>) : <p>Your administrator has not given you a role yet.</p>}
          <p>Best first move: open the <b>Demo Bank</b> engagement (if you see it) and follow <b>Your next step</b> on its dashboard. It is sample data, so try anything.</p>
        </>
      ),
    },
  ];
  const s = slides[i];
  const last = i === slides.length - 1;
  return (
    <div className="modal-bg tour-bg">
      <div className="tour" role="dialog" aria-modal="true" aria-label={s.title} tabIndex={-1} ref={ref}>
        <div className="tour-side" aria-hidden><Mark size={64} /><div className="wordmark">TRIPLE I</div></div>
        <div className="tour-main">
          <div className="eyebrow">Getting started · {i + 1} of {slides.length}</div>
          <h2>{s.title}</h2>
          <div className="tour-body">{s.body}</div>
          <div className="tour-foot">
            <div className="tour-dots" aria-hidden>{slides.map((_, k) => <span key={k} className={k === i ? "on" : ""} />)}</div>
            <div className="row">
              <button onClick={onClose}>{last ? "Close" : "Skip tour"}</button>
              {i > 0 && <button onClick={() => setI(i - 1)}>Back</button>}
              {!last && <button className="primary" onClick={() => setI(i + 1)}>Next</button>}
              {last && <a className="btn" href="/guide.html" target="_blank" rel="noreferrer">Open the guide map ↗</a>}
              {last && <button className="primary" onClick={onClose}>Let's start</button>}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
