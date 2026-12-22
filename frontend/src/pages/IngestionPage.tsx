import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { BarList, ChartCard, DV, DeltaChip, MetricCard, PageHead, Segments, StackedBars, type SeriesDef } from "../components/data/DataViz";
import { FileRows } from "../components/FileRows";
import { QueryBoundary } from "../components/states";
import { StateChip } from "../components/StatusBadge";
import { useRange } from "../state/useRange";
import type { FileStatus } from "../types/api";
import type { FileFlag, IngestionFile } from "../types/ingestion";
import { formatDateTime, formatPct10 } from "../utils/format";

const SERIES: SeriesDef[] = [
  { key: "accepted", label: "Accepted", color: DV.s1 },
  { key: "truncated", label: "Truncated (no trailer)", color: DV.s2 },
  { key: "rejected", label: "Rejected", color: DV.s3 },
];
const PAGE = 15;
const STATUS_TEXT: Record<FileStatus, string> = { RECEIVED: "Received", PARSED: "Accepted", PARSED_INCOMPLETE: "Truncated", REJECTED: "Rejected" };

function FileStatusChip({ f }: { f: IngestionFile }) {
  if (f.status === "REJECTED") return <StateChip tone="bad">{`Rejected ${f.reject_code ?? ""}`.trim()}</StateChip>;
  if (f.status === "PARSED_INCOMPLETE") return <StateChip tone="warn">Truncated</StateChip>;
  if (f.status === "PARSED") return <StateChip tone="good">Accepted</StateChip>;
  return <StateChip tone="neutral">{STATUS_TEXT[f.status]}</StateChip>;
}

function FileInspector({ file, onClose }: { file: IngestionFile; onClose: () => void }) {
  const q = useQuery({ queryKey: ["ingest-file", file.file_id], queryFn: () => api.getFile(file.file_id) });
  return (
    <aside className="dv-panel dv-inspector" aria-label="File detail">
      <div className="dv-section-title" style={{ marginTop: 0 }}>
        <h2>{file.original_name}</h2>
        <button type="button" onClick={onClose} aria-label="Close file detail">
          Close
        </button>
      </div>
      <p>
        <FileStatusChip f={file} /> {file.late ? <StateChip tone="warn" icon="clock">Late</StateChip> : null}
        {file.replays > 0 ? <StateChip tone="info" icon="layers">{`Replayed x${file.replays}`}</StateChip> : null}
      </p>
      {file.reject_title ? (
        <p className="banner error">
          <strong>{file.reject_code}</strong> {file.reject_title}
          {file.reject_detail ? ` (${file.reject_detail})` : ""}
        </p>
      ) : null}
      {file.status === "PARSED_INCOMPLETE" ? <p className="banner warn">The file ended before its Z trailer, so this store-day cannot be proven and is held back until a complete file arrives.</p> : null}
      <dl className="dv-kv">
        <dt>Store / till</dt>
        <dd>{file.store_id ? `${file.store_id} / ${file.till_id ?? "-"}` : "unknown (header not read)"}</dd>
        <dt>Business date</dt>
        <dd>{file.business_date ?? "-"}</dd>
        <dt>Received</dt>
        <dd>{formatDateTime(file.received_at)}</dd>
        <dt>Deliveries</dt>
        <dd>
          {file.receipts} ({file.replays} replay{file.replays === 1 ? "" : "s"} ignored)
        </dd>
        <dt>Records / row errors</dt>
        <dd>
          {file.record_rows ?? "-"} / {file.row_errors}
        </dd>
        <dt>Trailer</dt>
        <dd>{file.has_valid_trailer ? "present and valid" : "missing or invalid"}</dd>
      </dl>
      {file.store_id && file.business_date ? (
        <p>
          <Link to={`/stores/${file.store_id}/${file.business_date}`}>Open the store-day</Link> · <Link to={`/lineage/${file.store_id}/${file.business_date}`}>Trace its figure</Link>
        </p>
      ) : null}
      <h3>Details and rows</h3>
      <QueryBoundary query={q}>
        {(d) => (
          <>
            <p className="muted">
              sha256 <code>{d.sha256.slice(0, 16)}…</code> · {d.size_bytes} bytes · {d.rejected_rows.length} rejected rows
            </p>
            {d.receipts.length > 0 ? (
              <ul className="legend" aria-label="Deliveries">
                {d.receipts.map((r) => (
                  <li key={r.received_at}>
                    <span className={`chip chip-${r.is_replay ? "info" : "good"}`}>
                      {r.is_replay ? "Replay ignored" : "First delivery"} · {formatDateTime(r.received_at)}
                    </span>
                  </li>
                ))}
              </ul>
            ) : null}
            {d.status === "REJECTED" ? null : <FileRows fileId={file.file_id} />}
          </>
        )}
      </QueryBoundary>
    </aside>
  );
}

export function IngestionPage() {
  const range = useRange();
  const [status, setStatus] = useState<"" | FileStatus>("");
  const [flag, setFlag] = useState<"" | FileFlag>("");
  const [reason, setReason] = useState<string | null>(null);
  const [code, setCode] = useState<string | null>(null);
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<IngestionFile | null>(null);
  const sum = useQuery({ queryKey: ["ingest-summary", range], queryFn: () => api.getIngestionSummary(range) });
  const files = useQuery({
    queryKey: ["ingest-files", range, status, flag, reason, offset],
    queryFn: () => api.listIngestionFiles({ ...range, status: reason ? "REJECTED" : status || undefined, flag: flag || undefined, reason: reason ?? undefined, limit: PAGE, offset }),
    placeholderData: (prev) => prev,
  });
  const errors = useQuery({ queryKey: ["ingest-errors", range, code], queryFn: () => api.listRowErrors({ ...range, code: code ?? undefined, limit: 8 }) });
  const resetPage = () => setOffset(0);
  return (
    <section>
      <PageHead title="Ingestion" lead="What arrived from the tills: duplicates caught, truncated files held back, bad files rejected. Every file is traceable to its store-day." />
      <QueryBoundary query={sum}>
        {(d) => {
          const k = d.kpis;
          return (
            <>
              <div className="dv-grid kpis">
                <MetricCard
                  index={0}
                  label="Files received"
                  definition="Distinct till files stored in the range, identified by content hash. Replays of the same file are not counted twice."
                  value={k.files.value}
                  delta={<DeltaChip d={k.files} kind="count" better="up" />}
                  hint={`${formatPct10(d.clean_pct10)} clean (complete and accepted)`}
                  tone="info"
                />
                <MetricCard
                  index={1}
                  label="Replays ignored"
                  definition="The same file delivered again (identical content). It is recorded as a receipt and ignored: nothing is loaded twice."
                  value={k.replays.value}
                  delta={<DeltaChip d={k.replays} kind="count" better="down" />}
                  status={{ tone: "good", text: "Idempotent", icon: "shield" }}
                  hint="duplicate deliveries absorbed"
                />
                <MetricCard
                  index={2}
                  label="Truncated files"
                  definition="Files accepted without a valid Z trailer (cut short in transit). They load what is readable but the store-day cannot be reconciled until a complete file arrives."
                  value={k.truncated.value}
                  delta={<DeltaChip d={k.truncated} kind="count" better="down" />}
                  status={k.truncated.value ? { tone: "warn", text: "Held back" } : { tone: "good", text: "None" }}
                  tone={k.truncated.value ? "warn" : "good"}
                />
                <MetricCard
                  index={3}
                  label="Rejected files"
                  definition="Files refused before loading because of a file-level fault (F01-F09): unreadable, bad header, unknown till, wrong name, unsupported version, too large or out-of-window date."
                  value={k.rejected.value}
                  delta={<DeltaChip d={k.rejected} kind="count" better="down" />}
                  status={k.rejected.value ? { tone: "bad", text: "Quarantined" } : { tone: "good", text: "None" }}
                  tone={k.rejected.value ? "bad" : "good"}
                />
                <MetricCard
                  index={4}
                  label="Late arrivals"
                  definition="Files first received after D+1 02:00 IST for their business date. On-time rate = files not late / files received."
                  value={k.late.value}
                  delta={<DeltaChip d={k.late} kind="count" better="down" />}
                  hint={`${formatPct10(d.on_time_pct10)} on time`}
                  tone={k.late.value ? "warn" : "good"}
                />
                <MetricCard
                  index={5}
                  label="Row errors"
                  definition="Individual records refused inside an otherwise accepted file (E01-E07): bad CRC, wrong field count, bad value, wrong arithmetic, outside the business day, after the trailer."
                  value={k.row_errors.value}
                  delta={<DeltaChip d={k.row_errors} kind="count" better="down" />}
                  hint="records refused, file kept"
                />
              </div>
              <p className="muted" style={{ margin: "0 0 4px" }}>
                File outcomes: {k.accepted.value} accepted, {k.truncated.value} truncated, {k.rejected.value} rejected
              </p>
              <Segments
                label="File outcomes"
                parts={[
                  { key: "a", label: "Accepted", value: k.accepted.value, color: DV.s1 },
                  { key: "t", label: "Truncated", value: k.truncated.value, color: DV.s2 },
                  { key: "r", label: "Rejected", value: k.rejected.value, color: DV.s3 },
                ]}
              />
              <div className="dv-grid main-side" style={{ gridTemplateColumns: "minmax(0, 1.6fr) minmax(0, 1fr)" }}>
                <ChartCard
                  title="Files received per day"
                  subtitle={`${d.range.from} to ${d.range.to}: accepted, truncated and rejected files, stacked. Compared with ${d.previous_range.from} to ${d.previous_range.to}.`}
                  chart={<StackedBars data={d.daily} xKey="date" series={SERIES} />}
                  table={
                    <table className="table">
                      <caption className="sr-only">Files received per day</caption>
                      <thead>
                        <tr>
                          <th>Date</th>
                          <th className="num">Accepted</th>
                          <th className="num">Truncated</th>
                          <th className="num">Rejected</th>
                          <th className="num">Late</th>
                          <th className="num">Replays</th>
                        </tr>
                      </thead>
                      <tbody>
                        {d.daily.map((r) => (
                          <tr key={r.date}>
                            <td>{r.date}</td>
                            <td className="num">{r.accepted}</td>
                            <td className="num">{r.truncated}</td>
                            <td className="num">{r.rejected}</td>
                            <td className="num">{r.late}</td>
                            <td className="num">{r.replays}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  }
                />
                <div className="dv-panel">
                  <h3>Rejected files by reason</h3>
                  <p className="muted" style={{ marginTop: 0 }}>
                    Click a reason to list those files below.
                  </p>
                  <BarList
                    items={d.rejects_by_reason.map((r) => ({ code: r.code, label: r.title, count: r.count }))}
                    active={reason}
                    onPick={(c) => {
                      setReason(c);
                      setStatus("");
                      resetPage();
                    }}
                    empty="No rejected files in this range."
                  />
                </div>
              </div>
            </>
          );
        }}
      </QueryBoundary>

      <div className="dv-section-title">
        <h2>Files</h2>
        <span className="muted">Select a row to inspect the file, its deliveries and its rows.</span>
      </div>
      <div className="dv-filters">
        <div className="dv-chips" role="group" aria-label="File status">
          {([["", "All"], ["PARSED", "Accepted"], ["PARSED_INCOMPLETE", "Truncated"], ["REJECTED", "Rejected"]] as const).map(([v, label]) => (
            <button key={v} type="button" className={`dv-chip${status === v && !reason ? " is-on" : ""}`} aria-pressed={status === v && !reason} onClick={() => { setStatus(v); setReason(null); resetPage(); }}>
              {label}
            </button>
          ))}
        </div>
        <div className="dv-chips" role="group" aria-label="File flags">
          {([["", "Any delivery"], ["late", "Late"], ["replayed", "Replayed"], ["no_trailer", "No valid trailer"]] as const).map(([v, label]) => (
            <button key={v} type="button" className={`dv-chip${flag === v ? " is-on" : ""}`} aria-pressed={flag === v} onClick={() => { setFlag(v); resetPage(); }}>
              {label}
            </button>
          ))}
        </div>
        {reason ? (
          <button type="button" className="dv-chip is-on" onClick={() => { setReason(null); resetPage(); }}>
            Reason {reason} ✕
          </button>
        ) : null}
      </div>
      <div className="dv-grid main-side" style={selected ? undefined : { gridTemplateColumns: "1fr" }}>
        <QueryBoundary query={files} isEmpty={(d) => d.items.length === 0} emptyMessage="No files match these filters.">
          {(d) => (
            <div>
              <div className="table-wrap">
                <table className="table">
                  <caption className="sr-only">Received files</caption>
                  <thead>
                    <tr>
                      <th>File</th>
                      <th>Store-day</th>
                      <th>Outcome</th>
                      <th>Received</th>
                      <th className="num">Deliveries</th>
                      <th className="num">Row errors</th>
                    </tr>
                  </thead>
                  <tbody>
                    {d.items.map((f) => (
                      <tr
                        key={f.file_id}
                        className={`is-pick${selected?.file_id === f.file_id ? " is-selected" : ""}`}
                        tabIndex={0}
                        aria-label={`Inspect ${f.original_name}`}
                        onClick={() => setSelected(f)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" || e.key === " ") {
                            e.preventDefault();
                            setSelected(f);
                          }
                        }}
                      >
                        <td>{f.original_name}</td>
                        <td>{f.store_id ? `${f.store_id} ${f.business_date ?? ""}` : "-"}</td>
                        <td>
                          <FileStatusChip f={f} />
                          {f.late ? <StateChip tone="warn" icon="clock">Late</StateChip> : null}
                          {f.replays > 0 ? <StateChip tone="info" icon="layers">Replayed</StateChip> : null}
                        </td>
                        <td>{formatDateTime(f.received_at)}</td>
                        <td className="num">{f.receipts}</td>
                        <td className="num">{f.row_errors}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="pager">
                <button type="button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>
                  Previous
                </button>
                <span>
                  {offset + 1}-{offset + d.items.length} of {d.total}
                </span>
                <button type="button" disabled={d.next_offset === null} onClick={() => setOffset(d.next_offset ?? 0)}>
                  Next
                </button>
              </div>
            </div>
          )}
        </QueryBoundary>
        {selected ? <FileInspector key={selected.file_id} file={selected} onClose={() => setSelected(null)} /> : null}
      </div>

      <div className="dv-section-title">
        <h2>Row errors</h2>
        <span className="muted">Records refused inside accepted files.</span>
      </div>
      <QueryBoundary query={sum}>
        {(d) => (
          <div className="dv-grid cols-2">
            <div className="dv-panel">
              <h3>By error code</h3>
              <BarList items={d.row_errors_by_code.map((r) => ({ code: r.code, label: r.title, count: r.count }))} active={code} onPick={setCode} empty="No row errors in this range." />
            </div>
            <div className="dv-panel">
              <h3>{code ? `Recent ${code} rows` : "Recent refused rows"}</h3>
              <QueryBoundary query={errors} isEmpty={(e) => e.items.length === 0} emptyMessage="No refused rows.">
                {(e) => (
                  <table className="table">
                    <caption className="sr-only">Refused rows</caption>
                    <thead>
                      <tr>
                        <th>Code</th>
                        <th>File : line</th>
                        <th>Excerpt</th>
                      </tr>
                    </thead>
                    <tbody>
                      {e.items.map((r) => (
                        <tr key={`${r.file_id}-${r.line_no}`}>
                          <td>
                            <span className="dv-code" title={r.title ?? undefined}>{r.code}</span>
                          </td>
                          <td>
                            {r.original_name}:{r.line_no}
                          </td>
                          <td>
                            <code>{r.excerpt}</code>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </QueryBoundary>
            </div>
          </div>
        )}
      </QueryBoundary>
    </section>
  );
}
