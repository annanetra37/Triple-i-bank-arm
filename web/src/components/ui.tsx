import { ReactNode, createContext, useContext, useEffect, useRef, useState } from "react";
import { setReasonAsker } from "../api";
import { TERMS } from "../journey";

export function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  return (
    <div className="modal-bg" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal" role="dialog" aria-label={title}>
        <div className="row" style={{ justifyContent: "space-between", marginBottom: 10 }}>
          <h3 style={{ margin: 0 }}>{title}</h3>
          <button onClick={onClose} aria-label="Close">✕</button>
        </div>
        {children}
      </div>
    </div>
  );
}

export function Drawer({ title, onClose, children }: { title: ReactNode; onClose: () => void; children: ReactNode }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  return (
    <>
      <div className="drawer-bg" onClick={onClose} />
      <aside className="drawer">
        <div className="row" style={{ justifyContent: "space-between", marginBottom: 12 }}>
          <h2 style={{ margin: 0 }}>{title}</h2>
          <button onClick={onClose}>Close</button>
        </div>
        {children}
      </aside>
    </>
  );
}

export function Badge({ v, cls }: { v: any; cls?: string }) {
  if (v === null || v === undefined || v === "") return <span className="muted">–</span>;
  return <span className={`badge b-${cls ?? v}`}>{String(v)}</span>;
}

export function Tabs({ tabs, value, onChange }: { tabs: [string, string][]; value: string; onChange: (v: string) => void }) {
  return (
    <div className="tabs">
      {tabs.map(([k, l]) => (
        <button key={k} className={value === k ? "on" : ""} onClick={() => onChange(k)}>{l}</button>
      ))}
    </div>
  );
}

export function ErrorBox({ error }: { error: any }) {
  if (!error) return null;
  return <div className="alert err">{error.message || String(error)}</div>;
}

/**
 * Info point (ⓘ): click or tap for a plain-language explanation. Use `term` to pull the
 * shared glossary text from journey.js, or `text` for a field-specific note (or both).
 */
export function Info({ term, text, label }: { term?: string; text?: string; label?: string }) {
  const [pos, setPos] = useState<{ x: number; y: number; up: boolean } | null>(null);
  const btn = useRef<HTMLButtonElement>(null);
  const t = term ? TERMS[term] : undefined;
  const title = label || t?.[0] || "What is this?";
  useEffect(() => {
    if (!pos) return;
    const close = (e: Event) => {
      if (e instanceof KeyboardEvent && e.key !== "Escape") return;
      if (e instanceof MouseEvent && (e.target as HTMLElement).closest?.(".info-pop, .info")) return;
      setPos(null);
    };
    const onScroll = () => setPos(null);
    window.addEventListener("mousedown", close);
    window.addEventListener("keydown", close);
    window.addEventListener("scroll", onScroll, true);
    return () => { window.removeEventListener("mousedown", close); window.removeEventListener("keydown", close); window.removeEventListener("scroll", onScroll, true); };
  }, [pos]);
  const toggle = () => {
    if (pos) return setPos(null);
    const r = btn.current!.getBoundingClientRect();
    const w = Math.min(320, window.innerWidth - 24);
    setPos({ x: Math.max(12, Math.min(r.left + r.width / 2 - w / 2, window.innerWidth - w - 12)), y: r.bottom + 8 > window.innerHeight - 200 ? r.top - 8 : r.bottom + 8, up: r.bottom + 8 > window.innerHeight - 200 });
  };
  return (
    <>
      <button ref={btn} type="button" className="info" aria-label={`Explain: ${title}`} aria-expanded={!!pos} onClick={toggle}>i</button>
      {pos && (
        <span className="info-pop" role="dialog" aria-label={title}
          style={{ left: pos.x, top: pos.up ? undefined : pos.y, bottom: pos.up ? window.innerHeight - pos.y : undefined }}>
          <b>{title}</b>
          {t && <span>{t[1]}</span>}
          {text && <span>{text}</span>}
          <a href={`/guide.html#glossary`} target="_blank" rel="noreferrer">More in the guide ↗</a>
        </span>
      )}
    </>
  );
}


/* --- Reason prompt: any save that needs a reason opens this dialog (backlog rule 7) --- */
const ReasonCtx = createContext<null>(null);
export function ReasonProvider({ children }: { children: ReactNode }) {
  const [req, setReq] = useState<{ fields: string[]; message?: string; resolve: (v: string | null) => void } | null>(null);
  const [text, setText] = useState("");
  const ref = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    setReasonAsker((fields, message) => new Promise((resolve) => { setText(""); setReq({ fields, message, resolve }); }));
    return () => setReasonAsker(null);
  }, []);
  useEffect(() => { if (req) setTimeout(() => ref.current?.focus(), 30); }, [req]);
  const close = (v: string | null) => { req?.resolve(v); setReq(null); };
  return (
    <ReasonCtx.Provider value={null}>
      {children}
      {req && (
        <Modal title="Reason required" onClose={() => close(null)}>
          <p className="muted">
            {req.message || "This is a key judgement field."} The reason is stored permanently in the audit log
            next to the change ({req.fields.join(", ")}).
          </p>
          <textarea ref={ref} value={text} onChange={(e) => setText(e.target.value)}
            placeholder="e.g. Updated after the CRO interview on 12 May; see D04 p.7" />
          <div className="row" style={{ justifyContent: "flex-end", marginTop: 10 }}>
            <button onClick={() => close(null)}>Cancel</button>
            <button className="primary" disabled={!text.trim()} onClick={() => close(text.trim())}>Save with reason</button>
          </div>
        </Modal>
      )}
    </ReasonCtx.Provider>
  );
}
export const useReasonCtx = () => useContext(ReasonCtx);

export function ScorePick({ value, onChange, allowBlank, max = 5, min = 1, disabled }: {
  value: number | null; onChange: (v: number | null) => void; allowBlank?: boolean; max?: number; min?: number; disabled?: boolean;
}) {
  const opts = [];
  for (let i = min; i <= max; i++) opts.push(i);
  return (
    <div className="score-pick">
      {opts.map((i) => (
        <button key={i} disabled={disabled} className={value === i ? "on" : ""} onClick={() => onChange(i)}>{i}</button>
      ))}
      {allowBlank && <button disabled={disabled} className={value === null ? "on" : ""} onClick={() => onChange(null)} title="Blank">–</button>}
    </div>
  );
}

/** Password field with a show/hide eye button. */
export function PasswordInput({ id, value, onChange, autoComplete, required }: {
  id?: string; value: string; onChange: (v: string) => void; autoComplete?: string; required?: boolean;
}) {
  const [shown, setShown] = useState(false);
  return (
    <div className="pw-wrap">
      <input id={id} type={shown ? "text" : "password"} autoComplete={autoComplete} value={value}
        onChange={(e) => onChange(e.target.value)} required={required} spellCheck={false} autoCapitalize="off" />
      <button type="button" className="pw-eye" onClick={() => setShown((s) => !s)}
        aria-label={shown ? "Hide password" : "Show password"} aria-pressed={shown} title={shown ? "Hide password" : "Show password"}>
        <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z" />
          <circle cx="12" cy="12" r="3" />
          {shown && <line x1="3" y1="3" x2="21" y2="21" />}
        </svg>
      </button>
    </div>
  );
}
