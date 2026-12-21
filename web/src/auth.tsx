import { ReactNode, createContext, useContext } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, tokens } from "./api";

export type Me = {
  id: string; email: string; name: string; totp_enabled: boolean; needs_2fa_setup: boolean;
  two_factor_required?: boolean; email_enabled?: boolean;
  roles: { role: string; tenant_id: string | null; tenant_name: string | null }[];
};
const Ctx = createContext<{ me: Me | null; loading: boolean; has: (...r: string[]) => boolean; logout: () => void }>({
  me: null, loading: true, has: () => false, logout: () => {},
});

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["me"], queryFn: () => api<Me>("/auth/me"), enabled: !!tokens.access, retry: false });
  const me = q.data || null;
  const has = (...r: string[]) => !!me && me.roles.some((x) => r.includes(x.role));
  const logout = async () => {
    try { await api("/auth/logout", { method: "POST" }); } catch { /* ignore */ }
    tokens.clear(); qc.clear(); window.location.href = "/login";
  };
  return <Ctx.Provider value={{ me, loading: !!tokens.access && q.isLoading, has, logout }}>{children}</Ctx.Provider>;
}
export const useAuth = () => useContext(Ctx);

export const ROLE_LABELS: Record<string, string> = {
  admin: "Admin", library_admin: "Library admin", lead_reviewer: "Lead reviewer", consultant: "Consultant",
  bank_coordinator: "Bank coordinator", bank_risk_owner: "Bank risk owner", auditor: "Read-only (auditor)",
};
