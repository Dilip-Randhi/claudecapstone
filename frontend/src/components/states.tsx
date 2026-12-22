import type { ReactNode } from "react";
import { ApiError } from "../api/client";
import { Icon } from "./icons";

/** Skeleton placeholders instead of a spinner; the label stays available to screen readers. */
export function LoadingState({ label = "Loading" }: { label?: string }) {
  return (
    <div role="status" aria-live="polite" className="state loading">
      <span className="sr-only">{label}…</span>
      <div className="skeleton-grid" aria-hidden="true">
        <div className="skeleton sk-card" />
        <div className="skeleton sk-card" />
        <div className="skeleton sk-card" />
      </div>
      <div className="skeleton sk-block" aria-hidden="true" />
      <div className="skeleton sk-line" aria-hidden="true" />
      <div className="skeleton sk-line" aria-hidden="true" style={{ width: "45%" }} />
    </div>
  );
}
export function EmptyState({ message }: { message: string }) {
  return (
    <div className="state empty">
      <Icon name="empty" size={36} className="state-icon" />
      <span>{message}</span>
    </div>
  );
}
export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const msg = error instanceof ApiError ? `${error.problem.title}${error.problem.detail ? `: ${error.problem.detail}` : ""}` : error instanceof Error ? error.message : "Unknown error";
  return (
    <div role="alert" className="state error">
      <Icon name="warning" size={36} className="state-icon" />
      <span>{msg}</span>
      {onRetry ? (
        <button type="button" onClick={onRetry}>
          Retry
        </button>
      ) : null}
    </div>
  );
}

/** Renders loading / error / empty / content for a TanStack query result. */
export function QueryBoundary<T>({
  query,
  children,
  isEmpty,
  emptyMessage = "Nothing to show.",
}: {
  query: { data: T | undefined; isPending: boolean; error: unknown; refetch: () => unknown };
  children: (data: T) => ReactNode;
  isEmpty?: (data: T) => boolean;
  emptyMessage?: string;
}) {
  if (query.isPending) return <LoadingState />;
  if (query.error) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  if (query.data === undefined) return <EmptyState message={emptyMessage} />;
  if (isEmpty?.(query.data)) return <EmptyState message={emptyMessage} />;
  return <>{children(query.data)}</>;
}
