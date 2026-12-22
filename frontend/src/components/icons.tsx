import type { ReactNode } from "react";

export type IconName =
  | "awaiting" | "provisional" | "final" | "quarantined" | "clock" | "flag" | "warning" | "info" | "check" | "cross"
  | "empty" | "logo" | "calendar" | "user" | "signout" | "chevron" | "queue" | "runs" | "shield" | "trend" | "layers";

const PATHS: Record<IconName, ReactNode> = {
  awaiting: <circle cx="12" cy="12" r="8" strokeDasharray="3 3" />,
  provisional: (
    <>
      <circle cx="12" cy="12" r="8" />
      <path d="M12 4a8 8 0 0 1 0 16z" fill="currentColor" />
    </>
  ),
  final: (
    <>
      <circle cx="12" cy="12" r="8" />
      <path d="m8.5 12.3 2.5 2.5 4.5-5" />
    </>
  ),
  quarantined: (
    <>
      <circle cx="12" cy="12" r="8" />
      <path d="m9 9 6 6M15 9l-6 6" />
    </>
  ),
  clock: (
    <>
      <circle cx="12" cy="12" r="8" />
      <path d="M12 7.5V12l3 2" />
    </>
  ),
  flag: <path d="M6 20V4m0 1h11l-2 4 2 4H6" />,
  warning: (
    <>
      <path d="M12 4 3 19h18z" />
      <path d="M12 10v4m0 3v.01" />
    </>
  ),
  info: (
    <>
      <circle cx="12" cy="12" r="8" />
      <path d="M12 11v5m0-8v.01" />
    </>
  ),
  check: <path d="m5 12.5 4.5 4.5L19 7.5" />,
  cross: <path d="m6 6 12 12M18 6 6 18" />,
  empty: (
    <>
      <path d="M4 8l8-4 8 4v8l-8 4-8-4z" />
      <path d="M4 8l8 4 8-4M12 12v8" />
    </>
  ),
  logo: (
    <>
      <path d="M5 7h14M5 12h9M5 17h14" />
      <path d="m16 10.5 2 2 3-4" />
    </>
  ),
  calendar: (
    <>
      <rect x="4" y="6" width="16" height="14" rx="2" />
      <path d="M4 10h16M8 4v4m8-4v4" />
    </>
  ),
  user: (
    <>
      <circle cx="12" cy="9" r="3.5" />
      <path d="M5 20a7 7 0 0 1 14 0" />
    </>
  ),
  signout: <path d="M10 5H6a1 1 0 0 0-1 1v12a1 1 0 0 0 1 1h4M15 8l4 4-4 4M19 12H9" />,
  chevron: <path d="m7 10 5 5 5-5" />,
  queue: (
    <>
      <path d="M4 7h16M4 12h16M4 17h10" />
    </>
  ),
  runs: (
    <>
      <path d="M5 12a7 7 0 1 0 2.1-5" />
      <path d="M5 4v4h4" />
    </>
  ),
  shield: <path d="M12 3 5 6v6c0 4 3 7 7 9 4-2 7-5 7-9V6z" />,
  trend: <path d="m4 16 5-5 4 4 7-8" />,
  layers: (
    <>
      <path d="m12 4 8 4-8 4-8-4z" />
      <path d="m4 12 8 4 8-4M4 16l8 4 8-4" />
    </>
  ),
};

/** Inline SVG icon; decorative unless a title is given. Stroke follows currentColor. */
export function Icon({ name, size = 16, title, className }: { name: IconName; size?: number; title?: string; className?: string }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      role={title ? "img" : undefined}
      aria-label={title}
      aria-hidden={title ? undefined : true}
      focusable="false"
    >
      {PATHS[name]}
    </svg>
  );
}
