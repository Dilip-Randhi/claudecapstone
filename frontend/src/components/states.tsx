import type { ReactNode } from "react";
import { ApiError } from "../api/client";

export function LoadingState({ label = "Loading" }: { label?: string }) {
  return (
    <div role="status" aria-live="polite" className="state">
      ⏳ {label}…
    </div>
  );
}
export function EmptyState({ message }: { message: string }) {
  return <div className="state empty">∅ {message}</div>;
}
export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const msg = error instanceof ApiError ? `${error.problem.title}${error.problem.detail ? `: ${error.problem.detail}` : ""}` : error instanceof Error ? error.message : "Unknown error";
  return (
    <div role="alert" className="state error">
      ✗ {msg}
      {onRetry ? (
        <>
          {" "}
          <button type="button" onClick={onRetry}>
            Retry
          </button>
        </>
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
