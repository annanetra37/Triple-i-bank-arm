import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";
import { ROLE_LABELS } from "../auth";
import { ErrorBox, Modal } from "../components/ui";

export default function Admin() {
  const qc = useQueryClient();
  const tenants = useQuery({ queryKey: ["tenants"], queryFn: () => api<any[]>("/admin/tenants") });
  const users = useQuery({ queryKey: ["users"], queryFn: () => api<any[]>("/admin/users") });
  const [bank, setBank] = useState<any>({});
  const [userOpen, setUserOpen] = useState(false);
  const [secret, setSecret] = useState<string | null>(null);
  const addBank = useMutation({ mutationFn: () => api("/admin/tenants", { body: bank }), onSuccess: () => { setBank({}); qc.invalidateQueries({ queryKey: ["tenants"] }); } });
  const reset = useMutation({ mutationFn: (id: string) => api(`/admin/users/${id}/reset-password`, { method: "POST" }), onSuccess: (r: any) => setSecret(r.temporary_password) });
  const addRole = useMutation({ mutationFn: ({ id, role, tenant_id }: any) => api(`/admin/users/${id}/roles`, { body: { role, tenant_id } }), onSuccess: () => qc.invalidateQueries({ queryKey: ["users"] }) });
  const delRole = useMutation({ mutationFn: ({ id, role }: any) => api(`/admin/users/${id}/roles/${role}`, { method: "DELETE" }), onSuccess: () => qc.invalidateQueries({ queryKey: ["users"] }) });
  return (
    <>
      <h1>Banks and users</h1>
      <p className="muted">Each bank is a tenant: its data is isolated. Roles are enforced by the API. Role changes need a reason and are audited.</p>
      <ErrorBox error={addBank.error || reset.error || addRole.error || delRole.error} />
      <div className="grid g2">
        <div className="card">
          <h3>Banks</h3>
          <table><thead><tr><th>Code</th><th>Name</th></tr></thead><tbody>{(tenants.data || []).map((t) => <tr key={t.id}><td>{t.code}</td><td>{t.name}</td></tr>)}</tbody></table>
          <div className="row" style={{ marginTop: 10 }}>
            <input style={{ width: 90 }} placeholder="Code" value={bank.code || ""} onChange={(e) => setBank({ ...bank, code: e.target.value })} />
            <input style={{ flex: 1 }} placeholder="Bank name" value={bank.name || ""} onChange={(e) => setBank({ ...bank, name: e.target.value })} />
            <button className="primary" disabled={!bank.code || !bank.name} onClick={() => addBank.mutate()}>Add bank</button>
          </div>
        </div>
        <div className="card">
          <div className="row" style={{ justifyContent: "space-between" }}><h3>Users</h3><button className="primary" onClick={() => setUserOpen(true)}>Invite user</button></div>
          <table><thead><tr><th>User</th><th>Roles</th><th /></tr></thead>
            <tbody>{(users.data || []).map((u) => (
              <tr key={u.id}><td>{u.name}<div className="small muted">{u.email}{u.locked && " · locked"}{u.totp_enabled && " · 2FA"}</div></td>
                <td className="small">{u.roles.map((r: any) => <div key={r.role + r.tenant_id}>{ROLE_LABELS[r.role]}{r.tenant_name ? ` (${r.tenant_name})` : ""} <button className="link" onClick={() => delRole.mutate({ id: u.id, role: r.role })}>remove</button></div>)}
                  <select style={{ marginTop: 4 }} value="" onChange={(e) => { if (e.target.value) addRole.mutate({ id: u.id, role: e.target.value, tenant_id: null }); }}>
                    <option value="">+ add role…</option>{Object.entries(ROLE_LABELS).filter(([k]) => !k.startsWith("bank_")).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></td>
                <td><button className="link" onClick={() => reset.mutate(u.id)}>Reset password</button></td></tr>
            ))}</tbody></table>
        </div>
      </div>
      {userOpen && <InviteUser tenants={tenants.data || []} onClose={() => setUserOpen(false)} onDone={(pw: string | null) => { setUserOpen(false); setSecret(pw); qc.invalidateQueries({ queryKey: ["users"] }); }} />}
      {secret && <Modal title="Temporary password" onClose={() => setSecret(null)}><p>Give this to the user through a secure channel. They should change it on first login (Account page).</p><p><code style={{ fontSize: 16 }}>{secret}</code></p></Modal>}
    </>
  );
}

function InviteUser({ tenants, onClose, onDone }: any) {
  const [f, setF] = useState<any>({ role: "consultant" });
  const m = useMutation({ mutationFn: () => api("/admin/users", { body: { ...f, tenant_id: f.role.startsWith("bank_") ? f.tenant_id : null } }), onSuccess: (r: any) => onDone(r.temporary_password) });
  return (
    <Modal title="Invite user" onClose={onClose}>
      <ErrorBox error={m.error} />
      <div className="field"><label>Name</label><input value={f.name || ""} onChange={(e) => setF({ ...f, name: e.target.value })} /></div>
      <div className="field"><label>Email</label><input type="email" value={f.email || ""} onChange={(e) => setF({ ...f, email: e.target.value })} /></div>
      <div className="grid g2">
        <div className="field"><label>Role</label><select value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}>{Object.entries(ROLE_LABELS).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></div>
        {f.role.startsWith("bank_") && <div className="field"><label>Bank</label><select value={f.tenant_id || ""} onChange={(e) => setF({ ...f, tenant_id: e.target.value })}><option value="">Choose…</option>{tenants.map((t: any) => <option key={t.id} value={t.id}>{t.name}</option>)}</select></div>}
      </div>
      <p className="small muted">A temporary password is generated and shown once.</p>
      <button className="primary" disabled={!f.name || !f.email || (f.role.startsWith("bank_") && !f.tenant_id)} onClick={() => m.mutate()}>Invite</button>
    </Modal>
  );
}
