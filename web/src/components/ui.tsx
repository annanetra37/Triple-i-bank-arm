import { ReactNode, createContext, useContext, useEffect, useRef, useState } from "react";
import { setReasonAsker } from "../api";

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

export function Help({ text }: { text: string }) {
  return <span className="pill-help" title={text}>?</span>;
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
