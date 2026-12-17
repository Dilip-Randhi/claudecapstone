/** Cursor pagination: only "load more" is possible because cursors are opaque. */
export function Pagination({ nextCursor, loading, onMore, shown }: { nextCursor: string | null; loading?: boolean; onMore: () => void; shown: number }) {
  return (
    <div className="pager">
      <span>{shown} shown</span>
      {nextCursor ? (
        <button type="button" onClick={onMore} disabled={loading}>
          {loading ? "Loading…" : "Load more"}
        </button>
      ) : (
        <span className="muted">End of list</span>
      )}
    </div>
  );
}
