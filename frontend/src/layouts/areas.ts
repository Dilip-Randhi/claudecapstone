export type AreaId = "finance" | "data" | "ops";

export interface NavLinkDef {
  to: string;
  label: string;
  /** Extra path prefixes that keep this link active (detail pages). */
  also?: string[];
}

export const AREAS: { id: Exclude<AreaId, "ops">; label: string; home: string; links: NavLinkDef[] }[] = [
  {
    id: "finance",
    label: "Finance",
    home: "/finance",
    links: [
      { to: "/finance", label: "Overview" },
      { to: "/stores", label: "Stores", also: ["/map", "/lineage"] },
      { to: "/restatements", label: "Restatements" },
    ],
  },
  {
    id: "data",
    label: "Data Engineering",
    home: "/quality",
    links: [
      { to: "/quality", label: "Health" },
      { to: "/quality/ingestion", label: "Ingestion" },
      { to: "/quality/sources", label: "Sources" },
      { to: "/quality/datasets", label: "Datasets" },
      { to: "/quality/profiling", label: "Profiling" },
      { to: "/quality/scores", label: "Quality scores" },
      { to: "/quality/rules", label: "Rules" },
      { to: "/quality/monitoring", label: "Trends" },
      { to: "/quality/anomalies", label: "Anomalies" },
      { to: "/quality/health", label: "Pipeline" },
      { to: "/quality/resilience", label: "Resilience" },
    ],
  },
];

const under = (path: string, prefix: string) => path === prefix || path.startsWith(`${prefix}/`);

/** Which product area a route belongs to; operations pages (quarantine, runs) belong to neither area tab. */
export function areaOf(path: string): AreaId {
  if (under(path, "/quarantine") || under(path, "/runs")) return "ops";
  if (under(path, "/quality")) return "data";
  return "finance";
}

export function isLinkActive(path: string, link: NavLinkDef): boolean {
  if (link.to === "/quality") return path === "/quality";
  return [link.to, ...(link.also ?? [])].some((p) => under(path, p));
}
