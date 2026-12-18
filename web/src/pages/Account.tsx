import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";
import { ROLE_LABELS, useAuth } from "../auth";
import { ErrorBox, PasswordInput } from "../components/ui";

export default function Account() {
  const { me } = useAuth();
  const qc = useQueryClient();
  const [pw, setPw] = useState({ current_password: "", new_password: "" });
  const [setup, setSetup] = useState<any>(null);
  const [code, setCode] = useState("");
  const change = useMutation({ mutationFn: () => api("/auth/change-password", { body: pw }), onSuccess: () => setPw({ current_password: "", new_password: "" }) });
  const start = useMutation({ mutationFn: () => api("/auth/totp/setup", { method: "POST" }), onSuccess: setSetup });
  const enable = useMutation({ mutationFn: () => api("/auth/totp/enable", { body: { code } }), onSuccess: () => { setSetup(null); qc.invalidateQueries({ queryKey: ["me"] }); } });
  if (!me) return null;
  return (
    <>
      <h1>My account</h1>
      <p className="muted">{me.name} · {me.email} · {me.roles.map((r) => ROLE_LABELS[r.role]).join(", ")}</p>
      <div className="grid g2">
        <div className="card">
          <h3>Change password</h3>
          <ErrorBox error={change.error} />{change.isSuccess && <div className="alert ok">Password changed.</div>}
          <div className="field"><label htmlFor="pw-cur">Current password</label><PasswordInput id="pw-cur" autoComplete="current-password" value={pw.current_password} onChange={(v) => setPw({ ...pw, current_password: v })} /></div>
          <div className="field"><label htmlFor="pw-new">New password (10+ characters)</label><PasswordInput id="pw-new" autoComplete="new-password" value={pw.new_password} onChange={(v) => setPw({ ...pw, new_password: v })} /></div>
          <button className="primary" onClick={() => change.mutate()}>Change password</button>
        </div>
        <div className="card">
          <h3>Two-factor authentication</h3>
          <p className="small muted">Mandatory for Admin and Lead reviewer roles. Use any authenticator app (Google Authenticator, Microsoft Authenticator, 1Password…).</p>
          {me.totp_enabled ? <div className="alert ok">Two-factor authentication is on.</div> : (
            <>
              <ErrorBox error={start.error || enable.error} />
              {!setup && <button className="primary" onClick={() => start.mutate()}>Set up two-factor</button>}
              {setup && (
                <>
                  <p className="small">Add this key to your authenticator app (manual entry), then type the 6-digit code.</p>
                  <p><code style={{ fontSize: 15, letterSpacing: 1 }}>{setup.secret}</code></p>
                  <p className="small muted" style={{ wordBreak: "break-all" }}>{setup.otpauth_uri}</p>
                  <div className="row"><input style={{ width: 140 }} inputMode="numeric" value={code} onChange={(e) => setCode(e.target.value)} placeholder="123456" /><button className="primary" onClick={() => enable.mutate()}>Verify and enable</button></div>
                </>
              )}
            </>
          )}
        </div>
      </div>
    </>
  );
}
