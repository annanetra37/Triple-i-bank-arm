import { useEffect, useState } from "react";
import { Link, Navigate, NavLink, Outlet, Route, Routes, useLocation, useParams, useSearchParams } from "react-router-dom";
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
import ValueChain from "./pages/ValueChain";
import Peers from "./pages/Peers";
import Grouping from "./pages/Grouping";
import Scoring from "./pages/Scoring";
import Results from "./pages/Results";
import Checks from "./pages/Checks";
import Exports from "./pages/Exports";
import ExcelImport from "./pages/ExcelImport";
import AuditLog from "./pages/AuditLog";
import Library from "./pages/Library";
import Admin from "./pages/Admin";
import Account from "./pages/Account";
import ResetPassword from "./pages/ResetPassword";
import { Brand } from "./components/Brand";
import { JourneyBar, StepFooter, StepGuide } from "./components/Journey";
import { Tour, tourKey } from "./components/Tour";
import { LAST_ENGAGEMENT_KEY, PHASES, stepByNo, stepHref, stepsForPage, visibleSteps } from "./journey";

function Shell() {
  const { me, loading, has, logout } = useAuth();
  const { eid } = useParams();
  const loc = useLocation();
  const [params] = useSearchParams();
  const [tour, setTour] = useState(false);
  const [menu, setMenu] = useState(false);
  useEffect(() => setMenu(false), [loc.pathname, loc.search]);
  const eng = useQuery({ queryKey: ["engagement", eid], queryFn: () => api(`/engagements/${eid}`), enabled: !!eid });
  useEffect(() => { if (eid) localStorage.setItem(LAST_ENGAGEMENT_KEY, eid); }, [eid]);
  const mustSetup2fa = !!me && me.needs_2fa_setup && !!me.two_factor_required;
  useEffect(() => { if (me && !mustSetup2fa && !localStorage.getItem(tourKey(me.id))) setTour(true); }, [me, mustSetup2fa]);
  if (!tokens.access) return <Navigate to="/login" />;
  if (loading || !me) return <div className="main muted">Loading…</div>;
  if (mustSetup2fa && loc.pathname !== "/account") return <Navigate to="/account?setup2fa=1" replace />;
  const closeTour = () => { localStorage.setItem(tourKey(me.id), "1"); setTour(false); };
  const statuses: Record<number, string> = {};
  (eng.data?.steps || []).forEach((s: any) => (statuses[s.step_no] = s.status));
  const bankOnly = me.roles.every((r) => r.role.startsWith("bank_"));
  const segment = eid ? loc.pathname.split("/")[3] || "" : "";
  const pageSteps = eid ? stepsForPage(segment, params.get("tab")) : [];
  const here = loc.pathname + loc.search;
  const isActive = (href: string) => here === href || (!href.includes("?") && loc.pathname === href) ||
    (href.endsWith("?tab=l1") && loc.pathname === href.replace("?tab=l1", "") && !params.get("tab"));
  const mark = (n: number) => (statuses[n] === "Approved" ? <span className="nav-st done" title="Done">✓</span> : statuses[n] === "In review" ? <span className="nav-st review" title="In review">●</span> : null);
  return (
    <div className="app">
      <a className="skip" href="#main">Skip to content</a>
      <nav className={`side${menu ? " open" : ""}`} aria-label="Main">
        <div className="side-top">
          <Link to="/" className="side-brand"><Brand size={30} /></Link>
          <button className="menu-btn" aria-expanded={menu} onClick={() => setMenu(!menu)}>{menu ? "Close" : "Menu"}</button>
        </div>
        <NavLink to="/" end>Engagements</NavLink>
        {has("admin", "library_admin", "lead_reviewer", "consultant", "auditor") && <NavLink to="/library">Library</NavLink>}
        {has("admin", "auditor", "lead_reviewer", "consultant") && <NavLink to="/audit">Audit log</NavLink>}
        {has("admin") && <NavLink to="/admin">Banks and users</NavLink>}
        {eid && eng.data && (
          <div className="side-eng">
            <div className="sec">{eng.data.engagement.code} · {eng.data.tenant.name}</div>
            <NavLink to={`/e/${eid}`} end className="overview">Overview and next step</NavLink>
            {PHASES.map((p) => {
              const steps = visibleSteps(bankOnly).filter((s) => p.steps.includes(s.n));
              if (!steps.length) return null;
              return (
                <div key={p.key} className="side-phase">
                  <div className="ph">{p.name}</div>
                  {steps.map((s) => {
                    const href = stepHref(eid, s);
                    if (!href) return <span key={s.n} className="side-step planned" title="Coming in a later release"><span className="stepno">{s.n}</span>{s.title}<span className="soon">soon</span></span>;
                    return (
                      <Link key={s.n} to={href} className={`side-step${isActive(href) && pageSteps.includes(s.n) ? " active" : ""}`}>
                        <span className="stepno">{s.n}</span>{s.title}{mark(s.n)}
                      </Link>
                    );
                  })}
                  {p.key === "assess" && !bankOnly && <NavLink to={`/e/${eid}/checks`} className="side-step"><span className="stepno">Q</span>Quality checks</NavLink>}
                </div>
              );
            })}
            {!bankOnly && <NavLink to={`/e/${eid}/import`} className="side-step"><span className="stepno">⇅</span>Excel import</NavLink>}
            {!bankOnly && <NavLink to={`/e/${eid}/audit`} className="side-step"><span className="stepno">⟲</span>History (audit)</NavLink>}
          </div>
        )}
        <div className="sec">Help</div>
        <a href="/guide.html" target="_blank" rel="noreferrer">Guide and map ↗</a>
        <a href="#" onClick={(e) => { e.preventDefault(); setTour(true); }}>Take the tour</a>
        <div className="sec">Signed in</div>
        <NavLink to="/account">{me.name}</NavLink>
        <div className="small side-roles">{me.roles.map((r) => ROLE_LABELS[r.role] + (r.tenant_name ? ` (${r.tenant_name})` : "")).join(", ")}</div>
        <a href="#" onClick={(e) => { e.preventDefault(); logout(); }}>Sign out</a>
      </nav>
      <main className="main" id="main">
        {me.needs_2fa_setup && loc.pathname !== "/account" && <div className="alert warn">Your role requires two-factor authentication. <NavLink to="/account">Set it up now</NavLink>.</div>}
        {eid && eng.data?.engagement?.workshop_mode && <div className="alert warn"><b>Workshop in progress.</b> Every change is tagged [workshop] in the history. When the workshop ends, end it on the <NavLink to={`/e/${eid}/results`}>Runs and results</NavLink> page and run the engine again.</div>}
        {eid && eng.data && <JourneyBar eid={eid} statuses={statuses} current={pageSteps} bankOnly={bankOnly} />}
        {eid && pageSteps.length > 0 && <StepGuide key={pageSteps[0]} stepNos={pageSteps} statuses={statuses} />}
        <Outlet />
        {eid && eng.data && pageSteps.length > 0 && <StepFooter eid={eid} stepNos={pageSteps} statuses={statuses} bankOnly={bankOnly} />}
      </main>
      {tour && <Tour onClose={closeTour} />}
    </div>
  );
}

/** /go/step/:n — used by the guide map's "Open this step in the app" links. */
function GoToStep() {
  const { n } = useParams();
  const eid = localStorage.getItem(LAST_ENGAGEMENT_KEY);
  const s = stepByNo(Number(n));
  if (!eid || !s) return <Navigate to="/" state={{ pickFor: s?.n }} replace />;
  return <Navigate to={stepHref(eid, s) || `/e/${eid}`} replace />;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/reset-password" element={<ResetPassword />} />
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
        <Route path="/e/:eid/value-chain" element={<ValueChain />} />
        <Route path="/e/:eid/topics" element={<Topics />} />
        <Route path="/e/:eid/peers" element={<Peers />} />
        <Route path="/e/:eid/grouping" element={<Grouping />} />
        <Route path="/e/:eid/scoring" element={<Scoring />} />
        <Route path="/e/:eid/results" element={<Results />} />
        <Route path="/e/:eid/checks" element={<Checks />} />
        <Route path="/e/:eid/exports" element={<Exports />} />
        <Route path="/e/:eid/import" element={<ExcelImport />} />
        <Route path="/e/:eid/audit" element={<AuditLog />} />
      </Route>
      <Route path="/go/step/:n" element={<GoToStep />} />
      <Route path="*" element={<Navigate to="/" />} />
    </Routes>
  );
}
