import { useState, type ReactNode } from "react";

export function Tabs({ tabs, label }: { tabs: { id: string; title: string; content: ReactNode }[]; label: string }) {
  const [active, setActive] = useState(tabs[0]?.id ?? "");
  const current = tabs.find((t) => t.id === active) ?? tabs[0];
  return (
    <div>
      <div role="tablist" aria-label={label} className="tabs">
        {tabs.map((t) => (
          <button key={t.id} type="button" role="tab" aria-selected={t.id === active} className={t.id === active ? "tab active" : "tab"} onClick={() => setActive(t.id)}>
            {t.title}
          </button>
        ))}
      </div>
      <div role="tabpanel">{current?.content}</div>
    </div>
  );
}
