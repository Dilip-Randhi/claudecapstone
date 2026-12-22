import { useLayoutEffect, useRef, type ReactNode } from "react";
import { Link } from "react-router-dom";

export interface NavTabItem {
  to: string;
  label: string;
  active: boolean;
  badge?: ReactNode;
}

/**
 * Horizontal link tabs. The active tab draws its own underline (grows in with a transform animation), so it
 * always matches the tab width. The strip scrolls on narrow screens.
 */
export function NavTabs({ items, label, variant }: { items: NavTabItem[]; label: string; variant: "areas" | "sub" }) {
  const strip = useRef<HTMLElement>(null);
  const activeKey = items.find((i) => i.active)?.to ?? "";

  // Keep the active tab in view on narrow screens. The underline itself is pure CSS (always as wide as its tab).
  useLayoutEffect(() => {
    const s = strip.current;
    const el = s?.querySelector<HTMLElement>('[aria-current="page"]');
    if (!s || !el) return;
    const left = el.offsetLeft - 16;
    const right = el.offsetLeft + el.offsetWidth + 16;
    if (left < s.scrollLeft) s.scrollLeft = left;
    else if (right > s.scrollLeft + s.clientWidth) s.scrollLeft = right - s.clientWidth;
  }, [activeKey, items.length]);

  return (
    <nav ref={strip} aria-label={label} className={`navtabs is-${variant}`}>
      {items.map((i) => (
        <Link key={i.to} to={i.to} className="navtab" aria-current={i.active ? "page" : undefined}>
          {i.label}
          {i.badge}
        </Link>
      ))}
    </nav>
  );
}
