import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { api, tokens } from "../api";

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
    <div className="login card">
      <h1>ESG Materiality Toolkit</h1>
      <p className="muted">Sign in to continue</p>
      {err && <div className="alert err">{err}</div>}
      <form onSubmit={submit}>
        <div className="field"><label>Email</label><input type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required /></div>
        <div className="field"><label>Password</label><input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></div>
        {need2fa && <div className="field"><label>Two-factor code (authenticator app)</label><input inputMode="numeric" value={totp} onChange={(e) => setTotp(e.target.value)} autoFocus /></div>}
        <button className="primary" type="submit" style={{ width: "100%" }}>Sign in</button>
      </form>
      <p className="small muted" style={{ marginTop: 14 }}>Forgot your password? Ask an Admin to reset it. Accounts lock for 15 minutes after 5 failed attempts.</p>
    </div>
  );
}
