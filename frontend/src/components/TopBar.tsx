import { Link } from "react-router-dom";
import type { User } from "../types/api";
import { Icon } from "./icons";
import { NavTabs, type NavTabItem } from "./NavTabs";
import { UserMenu } from "./UserMenu";

export interface OpsLink {
  to: string;
  label: string;
  icon: "queue" | "runs";
  active: boolean;
  badge?: number;
}

/** Brand, the two product-area tabs (Finance, Data Engineering), operations shortcuts and the user menu. */
export function TopBar({ areas, ops, user, onLogout }: { areas: NavTabItem[]; ops: OpsLink[]; user: User; onLogout: () => void }) {
  return (
    <div className="topbar">
      <Link to="/" className="brand" aria-label="POS Feed Reconciliation home">
        <span className="brand-mark">
          <Icon name="logo" size={18} />
        </span>
        <span className="brand-name">
          POS Feed Reconciliation
          <small>Till files to trusted figures</small>
        </span>
      </Link>
      <NavTabs items={areas} label="Product areas" variant="areas" />
      <span className="topbar-spacer" />
      <div className="topbar-right">
        <nav className="ops-links" aria-label="Operations">
          {ops.map((o) => (
            <Link key={o.to} to={o.to} className="ops-link" aria-current={o.active ? "page" : undefined}>
              <Icon name={o.icon} />
              <span className="ops-label">{o.label}</span>
              {o.badge !== undefined ? (
                <span className="count" aria-label={`${o.badge} open cases`}>
                  {o.badge}
                </span>
              ) : null}
            </Link>
          ))}
        </nav>
        <UserMenu user={user} onLogout={onLogout} />
      </div>
    </div>
  );
}
