import { useState } from "react";
import { useSearchParams } from "react-router-dom";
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
  const enable = useMutation({ mutationFn: () => api("/auth/totp/enable", { body: { code } }), onSuccess: () => { setSetup(null); setCode(""); qc.invalidateQueries({ queryKey: ["me"] }); } });
  const [params] = useSearchParams();
  if (!me) return null;
  const forced = me.needs_2fa_setup && (me.two_factor_required || params.get("setup2fa"));
  return (
    <>
      <h1>My account</h1>
      <p className="muted">{me.name} · {me.email} · {me.roles.map((r) => ROLE_LABELS[r.role]).join(", ")}</p>
      {forced && (
        <div className="alert warn" role="status">
          <b>One more step before you start.</b> Your role ({me.roles.map((r) => ROLE_LABELS[r.role]).join(", ")}) protects client data, so it needs
          two-factor sign-in: a 6-digit code from an app on your phone, on top of your password. It takes about two minutes, below.
        </div>
      )}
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
          <p className="small muted">Mandatory for Admin and Lead reviewer roles. From then on, signing in asks for your password and the 6-digit code from your phone. Lost your phone? An Admin can reset it.</p>
          {me.totp_enabled ? <div className="alert ok">Two-factor authentication is on.</div> : (
            <>
              <ErrorBox error={start.error || enable.error} />
              {!setup && <button className="primary" onClick={() => start.mutate()}>Set up two-factor</button>}
              {setup && (
                <ol className="tfa-steps">
                  <li><b>Install an authenticator app</b> on your phone if you don't have one: Google Authenticator, Microsoft Authenticator or 1Password.</li>
                  <li><b>Scan this code</b> with the app (in the app: “+” or “Add account” → “Scan QR code”).
                    {setup.qr_svg && <img className="tfa-qr" alt="QR code for your authenticator app" src={`data:image/svg+xml;utf8,${encodeURIComponent(setup.qr_svg)}`} />}
                    <span className="small muted">Can't scan? Choose “Enter a setup key” and type: <code style={{ letterSpacing: 1 }}>{setup.secret}</code></span>
                  </li>
                  <li><b>Type the 6-digit code</b> the app now shows for “Triple I ESG Toolkit”:
                    <div className="row" style={{ marginTop: 6 }}><input style={{ width: 140 }} inputMode="numeric" autoComplete="one-time-code" aria-label="6-digit code" value={code} onChange={(e) => setCode(e.target.value)} placeholder="123456" /><button className="primary" onClick={() => enable.mutate()}>Verify and switch on</button></div>
                  </li>
                </ol>
              )}
            </>
          )}
        </div>
      </div>
    </>
  );
}
