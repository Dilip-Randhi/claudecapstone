import { useQuery } from "@tanstack/react-query";
import { NavLink, Navigate, Outlet } from "react-router-dom";
import { api } from "../api";
import { FilterBar } from "../components/FilterBar";
import { useAuth } from "../state/auth";

const FINANCE = [
  { to: "/finance", label: "Financial Overview", end: true },
  { to: "/map", label: "Store map" },
  { to: "/head-office", label: "Head office" },
];
const QUALITY = [
  { to: "/quality", label: "Overview Dashboard", end: true },
  { to: "/quality/sources", label: "Data Sources" },
  { to: "/quality/datasets", label: "Datasets" },
  { to: "/quality/profiling", label: "Profiling" },
  { to: "/quality/scores", label: "DQ Scores" },
  { to: "/quality/rules", label: "DQ Rules" },
  { to: "/quality/monitoring", label: "Monitoring & Trends" },
  { to: "/quality/anomalies", label: "Anomalies" },
  { to: "/quality/health", label: "Pipeline Health" },
];

export function AppLayout() {
  const { user, logout } = useAuth();
  const q = useQuery({ queryKey: ["quarantine", "count"], queryFn: () => api.listQuarantine({ status: "OPEN" }), enabled: user !== null });
  if (!user) return <Navigate to="/login" replace />;
  const cls = ({ isActive }: { isActive: boolean }) => (isActive ? "active" : undefined);
  return (
    <div className="shell">
      <a href="#main" className="skip">
        Skip to content
      </a>
      <header className="shell-top">
        <strong>POS Feed Reconciliation</strong>
        <span className="user">
          {user.username} ({user.role}){" "}
          <button type="button" onClick={logout}>
            Sign out
          </button>
        </span>
      </header>
      <aside className="sidebar">
        <nav aria-label="Main">
          <h2 className="nav-group">Financial Dashboard</h2>
          {FINANCE.map((l) => (
            <NavLink key={l.to} to={l.to} end={l.end} className={cls}>
              {l.label}
            </NavLink>
          ))}
          <h2 className="nav-group">Data Quality Dashboard</h2>
          {QUALITY.map((l) => (
            <NavLink key={l.to} to={l.to} end={l.end} className={cls}>
              {l.label}
            </NavLink>
          ))}
          <NavLink to="/quarantine" className={cls}>
            Quarantine{q.data ? <span className="count" aria-label={`${q.data.open_count} open cases`}>{q.data.open_count}</span> : null}
          </NavLink>
          <NavLink to="/runs" className={cls}>
            Runs &amp; backfills
          </NavLink>
        </nav>
      </aside>
      <div className="shell-main">
        <FilterBar />
        <main id="main" tabIndex={-1}>
          <Outlet />
        </main>
      </div>
    </div>
  );
}
