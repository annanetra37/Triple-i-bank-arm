import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { Brand } from "../components/Brand";
import { PasswordInput } from "../components/ui";

/** Opened from the reset email: /reset-password?token=… */
export default function ResetPassword() {
  const [params] = useSearchParams();
  const token = params.get("token") || "";
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [err, setErr] = useState("");
  const [done, setDone] = useState(false);
  const nav = useNavigate();
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr("");
    if (pw.length < 10) return setErr("Use at least 10 characters.");
    if (pw !== pw2) return setErr("The two passwords are different.");
    try { await api("/auth/reset-password", { body: { token, new_password: pw } }); setDone(true); }
    catch (ex: any) { setErr(ex.message); }
  };
  return (
    <div className="login-form" style={{ minHeight: "100vh" }}>
      <div className="login card">
        <div style={{ marginBottom: 16 }}><Brand size={34} /></div>
        <h2>Choose a new password</h2>
        {!token && <div className="alert err">This page needs the link from the reset email. <Link to="/login">Ask for a new link</Link>.</div>}
        {done ? (
          <>
            <div className="alert ok" role="status">Your password is changed. You can sign in with it now.</div>
            <button className="primary big" style={{ width: "100%" }} onClick={() => nav("/login")}>Go to sign in</button>
          </>
        ) : token && (
          <form onSubmit={submit}>
            {err && <div className="alert err" role="alert">{err}</div>}
            <div className="field"><label htmlFor="np">New password (10+ characters)</label><PasswordInput id="np" autoComplete="new-password" value={pw} onChange={setPw} required /></div>
            <div className="field"><label htmlFor="np2">Type it again</label><PasswordInput id="np2" autoComplete="new-password" value={pw2} onChange={setPw2} required /></div>
            <button className="primary big" type="submit" style={{ width: "100%" }}>Save new password</button>
          </form>
        )}
      </div>
    </div>
  );
}
