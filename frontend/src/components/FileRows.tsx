import { useInfiniteQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api";
import type { FileRow } from "../types/api";
import { DataTable } from "./DataTable";
import { Money } from "./Money";
import { Pagination } from "./Pagination";
import { ErrorState, LoadingState } from "./states";

/** Paged rows of a file with source line numbers; selecting a row shows the raw record. */
export function FileRows({ fileId }: { fileId: number }) {
  const q = useInfiniteQuery({
    queryKey: ["file-rows", fileId],
    queryFn: ({ pageParam }) => api.getFileRows(fileId, pageParam),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
  const [selected, setSelected] = useState<FileRow | null>(null);
  if (q.isPending) return <LoadingState label="Loading rows" />;
  if (q.error) return <ErrorState error={q.error} onRetry={() => void q.refetch()} />;
  const rows = q.data.pages.flatMap((p) => p.items);
  const last = q.data.pages[q.data.pages.length - 1];
  return (
    <div>
      <DataTable
        caption={`Rows of file ${fileId}`}
        rows={rows}
        rowKey={(r) => r.source_line_no}
        empty="This file has no loaded rows."
        columns={[
          { key: "ln", header: "Line", align: "right", render: (r) => r.source_line_no },
          { key: "t", header: "Type", render: (r) => r.record_type },
          { key: "x", header: "Txn / line", render: (r) => (r.txn_no === null ? "-" : `${r.txn_no}${r.line_no === null ? "" : `/${r.line_no}`}`) },
          { key: "d", header: "Detail", render: (r) => (r.record_type === "L" ? `${r.txn_type ?? ""} ${r.sku ?? ""} x${r.qty ?? ""}` : (r.tender ?? "")) },
          { key: "a", header: "Amount", align: "right", render: (r) => <Money value={r.record_type === "L" ? r.line_amount : r.amount} /> },
          {
            key: "raw",
            header: "Raw",
            render: (r) => (
              <button type="button" onClick={() => setSelected(r)} aria-label={`Show raw record for line ${r.source_line_no}`}>
                Raw
              </button>
            ),
          },
        ]}
      />
      <Pagination shown={rows.length} nextCursor={last?.next_cursor ?? null} loading={q.isFetchingNextPage} onMore={() => void q.fetchNextPage()} />
      {selected ? (
        <p role="status">
          Raw record at line {selected.source_line_no}: <code>{selected.raw}</code>
        </p>
      ) : null}
    </div>
  );
}
