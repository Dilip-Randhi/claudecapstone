import { useEffect, useRef, useState } from "react";
import type { User } from "../types/api";
import { Icon } from "./icons";

/** Avatar button with a popover showing the signed-in user, their role and Sign out. */
export function UserMenu({ user, onLogout }: { user: User; onLogout: () => void }) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => {
      if (root.current && !root.current.contains(e.target as Node)) setOpen(false);
    };
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", away);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);
  return (
    <div className="user-menu" ref={root}>
      <button type="button" className="user-btn" aria-haspopup="true" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        <span className="avatar" aria-hidden="true">
          {user.username.slice(0, 2)}
        </span>
        <span className="user-name">{user.username}</span>
        <Icon name="chevron" size={14} />
      </button>
      {open ? (
        <div className="user-pop" role="group" aria-label="Account">
          <div className="user-pop-head">
            <strong>{user.username}</strong>
            <span className="role-chip">{user.role}</span>
          </div>
          <button type="button" onClick={onLogout}>
            <Icon name="signout" /> Sign out
          </button>
        </div>
      ) : null}
    </div>
  );
}
