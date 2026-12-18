import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { api, tokens } from "../api";
import { Brand } from "../components/Brand";
import { PasswordInput } from "../components/ui";
import { PHASES } from "../journey";

export default function Login() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [totp, setTotp] = useState("");
  const [need2fa, setNeed2fa] = useState(false);
  const [err, setErr] = useState("");
  const nav = useNavigate();
  const qc = useQueryClient();
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr("");
    try {
      const r = await api("/auth/login", { body: { email, password, totp: totp || null } });
      tokens.set(r.access_token, r.refresh_token);
      qc.setQueryData(["me"], r.user);
      nav("/");
      window.location.reload();
    } catch (ex: any) {
      if (ex.message === "two_factor_required") { setNeed2fa(true); return; }
      setErr(ex.message);
    }
  };
  return (
    <div className="login-page">
      <aside className="login-hero">
        <Brand size={56} product={false} />
        <div>
          <h1>ESG Materiality Toolkit</h1>
          <p>From a bank's documents to a defensible IFRS S1/S2 materiality result, step by step. Every number traceable, every judgement explained.</p>
          <ol className="login-phases">{PHASES.map((p) => <li key={p.key}>{p.name}</li>)}</ol>
        </div>
        <a href="/guide.html" target="_blank" rel="noreferrer">New to the toolkit? Read the guide ↗</a>
      </aside>
      <div className="login-form">
        <div className="login card">
          <h2>Sign in</h2>
          <p className="muted">Use the account your administrator created for you.</p>
          {err && <div className="alert err" role="alert">{err}</div>}
          <form onSubmit={submit}>
            <div className="field"><label htmlFor="email">Email</label><input id="email" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required /></div>
            <div className="field"><label htmlFor="pw">Password</label><PasswordInput id="pw" autoComplete="current-password" value={password} onChange={setPassword} required /></div>
            {need2fa && <div className="field"><label htmlFor="totp">Two-factor code (authenticator app)</label><input id="totp" inputMode="numeric" value={totp} onChange={(e) => setTotp(e.target.value)} autoFocus /></div>}
            <button className="primary big" type="submit" style={{ width: "100%" }}>Sign in</button>
          </form>
          <p className="small muted" style={{ marginTop: 14 }}>Forgot your password? Ask an Admin to reset it. Accounts lock for 15 minutes after 5 failed attempts.</p>
        </div>
      </div>
    </div>
  );
}
