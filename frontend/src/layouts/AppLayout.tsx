import { useQuery } from "@tanstack/react-query";
import { NavLink, Navigate, Outlet } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../state/auth";

export function AppLayout() {
  const { user, logout } = useAuth();
  const q = useQuery({ queryKey: ["quarantine", "count"], queryFn: () => api.listQuarantine({ status: "OPEN" }), enabled: user !== null });
  if (!user) return <Navigate to="/login" replace />;
  const cls = ({ isActive }: { isActive: boolean }) => (isActive ? "active" : undefined);
  return (
    <div className="app">
      <a href="#main" className="skip">
        Skip to content
      </a>
      <header className="topbar">
        <strong>POS Recon</strong>
        <nav aria-label="Main">
          <NavLink to="/" end className={cls}>
            Map
          </NavLink>
          <NavLink to="/head-office" className={cls}>
            Head office
          </NavLink>
          <NavLink to="/quarantine" className={cls}>
            Quarantine{q.data ? <span className="count" aria-label={`${q.data.open_count} open cases`}>{q.data.open_count}</span> : null}
          </NavLink>
          <NavLink to="/runs" className={cls}>
            Runs
          </NavLink>
        </nav>
        <span className="user">
          {user.username} ({user.role}){" "}
          <button type="button" onClick={logout}>
            Sign out
          </button>
        </span>
      </header>
      <main id="main" tabIndex={-1}>
        <Outlet />
      </main>
    </div>
  );
}
