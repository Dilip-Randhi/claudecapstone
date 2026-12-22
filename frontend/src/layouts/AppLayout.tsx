import { useQuery } from "@tanstack/react-query";
import { Navigate, Outlet, useLocation } from "react-router-dom";
import { api } from "../api";
import { FilterBar } from "../components/FilterBar";
import { NavTabs } from "../components/NavTabs";
import { TopBar, type OpsLink } from "../components/TopBar";
import { useAuth } from "../state/auth";
import { AREAS, areaOf, isLinkActive } from "./areas";

export function AppLayout() {
  const { user, logout } = useAuth();
  const { pathname } = useLocation();
  const q = useQuery({ queryKey: ["quarantine", "count"], queryFn: () => api.listQuarantine({ status: "OPEN" }), enabled: user !== null });
  if (!user) return <Navigate to="/login" replace />;

  const area = areaOf(pathname);
  const current = AREAS.find((a) => a.id === area);
  const areaTabs = AREAS.map((a) => ({ to: a.home, label: a.label, active: a.id === area }));
  const ops: OpsLink[] = [
    { to: "/quarantine", label: "Quarantine", icon: "queue", active: pathname.startsWith("/quarantine"), badge: q.data?.open_count },
    { to: "/runs", label: "Runs & backfills", icon: "runs", active: pathname.startsWith("/runs") },
  ];
  return (
    <div className={`shell${current ? " has-sub" : ""}`}>
      <a href="#main" className="skip">
        Skip to content
      </a>
      <header className="shell-nav">
        <TopBar areas={areaTabs} ops={ops} user={user} onLogout={logout} />
        {current ? (
          <div className="subnav">
            <div className="subnav-inner">
              <NavTabs
                key={current.id}
                label={`${current.label} pages`}
                variant="sub"
                items={current.links.map((l) => ({ to: l.to, label: l.label, active: isLinkActive(pathname, l) }))}
              />
            </div>
          </div>
        ) : null}
      </header>
      <div className="contextbar">
        <FilterBar />
      </div>
      <div className="shell-main">
        <main id="main" tabIndex={-1}>
          <div key={pathname} className="page-enter">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}
