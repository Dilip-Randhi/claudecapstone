import type { ReactNode } from "react";

/** Consistent page title block: the title matches the sub-navigation label, with a short sub-title. */
export function PageHeader({ title, sub, actions }: { title: string; sub?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="pagehead">
      <div>
        <h1>{title}</h1>
        {sub ? <p className="pagehead-sub">{sub}</p> : null}
      </div>
      {actions ? <div className="pagehead-actions">{actions}</div> : null}
    </header>
  );
}
