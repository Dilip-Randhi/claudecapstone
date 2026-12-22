import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { StoreBreadcrumbs } from "../components/Breadcrumbs";
import { api } from "../api";
import { DataTable } from "../components/DataTable";
import { FileRows } from "../components/FileRows";
import { Money } from "../components/Money";
import { QueryBoundary } from "../components/states";

export function LineagePage() {
  const { store = "", date = "" } = useParams();
  const [sp, setSp] = useSearchParams();
  const version = sp.get("version") ? Number(sp.get("version")) : undefined;
  const q = useQuery({ queryKey: ["lineage", store, date, version], queryFn: () => api.getLineage(store, date, version) });
  const [fileId, setFileId] = useState<number | null>(null);
  return (
    <QueryBoundary query={q}>
      {(d) => (
        <section>
          <StoreBreadcrumbs store={store} date={date} tail={[{ label: "Lineage" }]} />
          <h1>
            Lineage · {d.store_id} · {d.business_date}
          </h1>
          <p>
            Version{" "}
            <select aria-label="Version" value={d.version} onChange={(e) => { setSp({ version: e.target.value }); setFileId(null); }}>
              {d.versions_available.map((v) => (
                <option key={v} value={v}>
                  v{v}
                </option>
              ))}
            </select>{" "}
            ({d.status}) net <Money value={d.net_sales} paise={d.net_sales_paise} />
          </p>
          <p className="muted">Figures hash {d.figures_hash.slice(0, 16)}…</p>
          <h2>Contributing files</h2>
          <DataTable
            caption="Files contributing to this version"
            rows={d.files}
            rowKey={(f) => f.file_id}
            empty="No files recorded for this version."
            columns={[
              { key: "t", header: "Till", render: (f) => f.till_id },
              { key: "f", header: "File", render: (f) => <button type="button" className="link" onClick={() => setFileId(f.file_id)}>{f.original_name}</button> },
              { key: "l", header: "Lines", align: "right", render: (f) => f.line_rows },
              { key: "p", header: "Payments", align: "right", render: (f) => f.payment_rows },
              { key: "n", header: "Net contribution", align: "right", render: (f) => <Money value={f.net} paise={f.net_paise} /> },
            ]}
          />
          <h2>Lines{fileId !== null ? ` of file ${fileId}` : ""}</h2>
          {fileId !== null ? <FileRows key={fileId} fileId={fileId} /> : <p className="muted">Select a file to see its lines and raw records.</p>}
        </section>
      )}
    </QueryBoundary>
  );
}
