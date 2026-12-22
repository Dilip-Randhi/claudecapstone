import { Link } from "react-router-dom";

/** Shown on the Financial Dashboard: figures there are clean data only, so held-back days are named. */
export function IssuesBanner({ excluded }: { excluded: number }) {
  if (excluded === 0) return <div className="banner" role="status">✓ No store-days are held back: every total below is complete.</div>;
  return (
    <div className="banner warn" role="status">
      ⚠ {excluded} store-day{excluded === 1 ? "" : "s"} quarantined and not in these totals.{" "}
      <Link to="/quality/anomalies">See the issues</Link>
    </div>
  );
}
