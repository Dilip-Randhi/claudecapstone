import { Link } from "react-router-dom";
import { Icon } from "./icons";

/** Shown on the Financial Dashboard: figures there are clean data only, so held-back days are named. */
export function IssuesBanner({ excluded }: { excluded: number }) {
  if (excluded === 0)
    return (
      <div className="banner ok" role="status">
        <Icon name="final" size={18} />
        <span>No store-days are held back: every total below is complete.</span>
      </div>
    );
  return (
    <div className="banner warn" role="status">
      <Icon name="warning" size={18} />
      <span>
        {excluded} store-day{excluded === 1 ? "" : "s"} quarantined and not in these totals. <Link to="/quality/anomalies">See the issues</Link>
      </span>
    </div>
  );
}
