import { Navigate, NavLink, Outlet, Route, Routes, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api, tokens } from "./api";
import { ROLE_LABELS, useAuth } from "./auth";
import Login from "./pages/Login";
import Home from "./pages/Home";
import Dashboard from "./pages/Dashboard";
import Profile from "./pages/Profile";
import Documents from "./pages/Documents";
import LoanBook from "./pages/LoanBook";
import Topics from "./pages/Topics";
import Peers from "./pages/Peers";
import Grouping from "./pages/Grouping";
import Scoring from "./pages/Scoring";
import Results from "./pages/Results";
import Checks from "./pages/Checks";
import Exports from "./pages/Exports";
import AuditLog from "./pages/AuditLog";
import Library from "./pages/Library";
import Admin from "./pages/Admin";
import Account from "./pages/Account";

function Shell() {
  const { me, loading, has, logout } = useAuth();
  const { eid } = useParams();
  const eng = useQuery({ queryKey: ["engagement", eid], queryFn: () => api(`/engagements/${eid}`), enabled: !!eid });
  if (!tokens.access) return <Navigate to="/login" />;
  if (loading || !me) return <div className="main muted">Loading…</div>;
  const steps: Record<number, string> = {};
  (eng.data?.steps || []).forEach((s: any) => (steps[s.step_no] = s.status));
  const st = (n: number) => (steps[n] === "Approved" ? " ✓" : steps[n] === "In review" ? " •" : "");
  const bankOnly = me.roles.every((r) => r.role.startsWith("bank_"));
  return (
    <div className="app">
      <nav className="side">
        <div className="logo">ESG Materiality Toolkit<small>IFRS S1/S2 preparation</small></div>
        <NavLink to="/" end>Engagements</NavLink>
        {has("admin", "library_admin", "lead_reviewer", "consultant", "auditor") && <NavLink to="/library">Library</NavLink>}
        {has("admin", "auditor", "lead_reviewer", "consultant") && <NavLink to="/audit">Audit log</NavLink>}
        {has("admin") && <NavLink to="/admin">Banks and users</NavLink>}
        <a href="/guide.html" target="_blank" rel="noreferrer">User guide ↗</a>
        {eid && eng.data && (
          <>
            <div className="sec">{eng.data.engagement.code}</div>
            <NavLink to={`/e/${eid}`} end>Dashboard</NavLink>
            {!bankOnly && <NavLink to={`/e/${eid}/profile`}><span className="stepno">0</span>Profile and horizons{st(0)}</NavLink>}
            <NavLink to={`/e/${eid}/documents`}><span className="stepno">1</span>Documents{st(1)}</NavLink>
            {!bankOnly && <>
              <NavLink to={`/e/${eid}/loanbook`}><span className="stepno">2</span>Loan book{st(2)}</NavLink>
              <NavLink to={`/e/${eid}/topics`}><span className="stepno">4</span>Layers 1–3{st(4)}{st(5)}</NavLink>
              <NavLink to={`/e/${eid}/peers`}><span className="stepno">6</span>Peers{st(6)}</NavLink>
              <NavLink to={`/e/${eid}/grouping`}><span className="stepno">7</span>Grouping{st(7)}</NavLink>
              <NavLink to={`/e/${eid}/scoring`}><span className="stepno">8</span>Scoring{st(8)}</NavLink>
            </>}
            <NavLink to={`/e/${eid}/results`}><span className="stepno">9</span>Runs and results{st(9)}</NavLink>
            {!bankOnly && <>
              <NavLink to={`/e/${eid}/checks`}>Quality checks</NavLink>
              <NavLink to={`/e/${eid}/exports`}><span className="stepno">13</span>Exports{st(13)}</NavLink>
              <NavLink to={`/e/${eid}/audit`}>History (audit)</NavLink>
            </>}
          </>
        )}
        <div className="sec">Signed in</div>
        <NavLink to="/account">{me.name}</NavLink>
        <div className="small" style={{ padding: "0 10px", opacity: .7 }}>{me.roles.map((r) => ROLE_LABELS[r.role] + (r.tenant_name ? ` (${r.tenant_name})` : "")).join(", ")}</div>
        <a href="#" onClick={(e) => { e.preventDefault(); logout(); }}>Sign out</a>
      </nav>
      <main className="main">
        {me.needs_2fa_setup && <div className="alert warn">Your role requires two-factor authentication. <NavLink to="/account">Set it up now</NavLink>.</div>}
        <Outlet />
      </main>
    </div>
  );
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route element={<Shell />}>
        <Route path="/" element={<Home />} />
        <Route path="/library" element={<Library />} />
        <Route path="/audit" element={<AuditLog />} />
        <Route path="/admin" element={<Admin />} />
        <Route path="/account" element={<Account />} />
        <Route path="/e/:eid" element={<Dashboard />} />
        <Route path="/e/:eid/profile" element={<Profile />} />
        <Route path="/e/:eid/documents" element={<Documents />} />
        <Route path="/e/:eid/loanbook" element={<LoanBook />} />
        <Route path="/e/:eid/topics" element={<Topics />} />
        <Route path="/e/:eid/peers" element={<Peers />} />
        <Route path="/e/:eid/grouping" element={<Grouping />} />
        <Route path="/e/:eid/scoring" element={<Scoring />} />
        <Route path="/e/:eid/results" element={<Results />} />
        <Route path="/e/:eid/checks" element={<Checks />} />
        <Route path="/e/:eid/exports" element={<Exports />} />
        <Route path="/e/:eid/audit" element={<AuditLog />} />
      </Route>
      <Route path="*" element={<Navigate to="/" />} />
    </Routes>
  );
}
