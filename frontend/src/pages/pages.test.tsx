import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import { renderPage } from "../test/render";
import { CasePage } from "./CasePage";
import { HeadOfficePage } from "./HeadOfficePage";
import { LineagePage } from "./LineagePage";
import { MapPage } from "./MapPage";
import { QuarantinePage } from "./QuarantinePage";
import { RunsPage } from "./RunsPage";
import { StorePage } from "./StorePage";
import { TillPage } from "./TillPage";

// Leaflet needs real layout; stub react-leaflet so the page logic (markers, tooltips, side panel) is testable.
vi.mock("react-leaflet", () => ({
  MapContainer: ({ children }: { children: ReactNode }) => <div data-testid="map">{children}</div>,
  TileLayer: () => null,
  GeoJSON: () => <div data-testid="india-outline" />,
  CircleMarker: ({ children, eventHandlers }: { children: ReactNode; eventHandlers?: { click?: () => void } }) => (
    <div data-testid="marker" onClick={eventHandlers?.click}>
      {children}
    </div>
  ),
  Tooltip: ({ children }: { children: ReactNode }) => <div>{children}</div>,
}));

describe("MapPage", () => {
  it("shows stores, legend, totals and the needs-attention panel", async () => {
    renderPage(<MapPage />);
    expect(screen.getByText(/Loading stores/)).toBeInTheDocument();
    expect(await screen.findAllByTestId("marker")).toHaveLength(12);
    expect(screen.getByLabelText("Legend")).toHaveTextContent(/Quarantined/);
    const side = screen.getByLabelText(/Needs attention and totals/);
    expect(await within(side).findByText(/Held back/)).toBeInTheDocument();
    expect(within(side).getByText(/Quarantined \(1\)/)).toBeInTheDocument();
    expect(within(side).getAllByText(/S003 Banjara Hills/).length).toBeGreaterThan(0);
  });

  it("filters by region", async () => {
    const user = userEvent.setup();
    renderPage(<MapPage />);
    await screen.findAllByTestId("marker");
    await user.selectOptions(screen.getByLabelText("Region"), "North");
    expect(screen.getAllByTestId("marker")).toHaveLength(3);
  });
});

describe("StorePage", () => {
  it("shows tills, versions and the under-review banner for a quarantined store-day", async () => {
    renderPage(<StorePage />, { route: "/stores/S003/2026-12-01", path: "/stores/:store/:date" });
    expect(await screen.findByRole("heading", { name: /S003 Banjara Hills/ })).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent(/under review/);
    expect(screen.getByText(/Open quarantine case/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Till T02/ })).toBeInTheDocument();
    expect(screen.getByRole("table", { name: /Published versions/ })).toBeInTheDocument();
  });

  it("shows an error state for an unknown store-day", async () => {
    renderPage(<StorePage />, { route: "/stores/S999/2026-12-01", path: "/stores/:store/:date" });
    expect(await screen.findByRole("alert")).toHaveTextContent(/not found/i);
  });
});

describe("TillPage and LineagePage", () => {
  it("shows failing rule R04 with expected vs actual and paged rows", async () => {
    renderPage(<TillPage />, { route: "/stores/S003/2026-12-01/tills/T02", path: "/stores/:store/:date/tills/:till" });
    expect(await screen.findByText(/R04 Line count/)).toBeInTheDocument();
    expect(screen.getByText("✗ Fail")).toBeInTheDocument();
    expect(await screen.findByRole("table", { name: /Rows of file/ })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Load more/ })).toBeInTheDocument();
  });

  it("lists contributing files and opens lines and the raw record", async () => {
    const user = userEvent.setup();
    renderPage(<LineagePage />, { route: "/lineage/S001/2026-11-20", path: "/lineage/:store/:date" });
    const table = await screen.findByRole("table", { name: /Files contributing/ });
    await user.click(within(table).getAllByRole("button")[0] as HTMLElement);
    await user.click((await screen.findAllByRole("button", { name: /raw record for line 2/ }))[0] as HTMLElement);
    expect(await screen.findByRole("status")).toHaveTextContent(/Raw record at line 2/);
  });
});

describe("QuarantinePage and CasePage", () => {
  it("lists open cases and filters by reason", async () => {
    const user = userEvent.setup();
    renderPage(<QuarantinePage />);
    expect(await screen.findByRole("link", { name: "#1" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "#3" })).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText("Reason"), "R08");
    expect(await screen.findByRole("link", { name: "#2" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "#1" })).toBeNull();
  });

  it("gates the release form by role and labels the fallback explanation", async () => {
    const user = userEvent.setup();
    const { unmount } = renderPage(<CasePage />, { route: "/quarantine/3", path: "/quarantine/:caseId", role: "viewer" });
    expect(await screen.findByText(/requires the approver role/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Explain \(quick\)/ }));
    expect(await screen.findByText(/deterministic template, not AI/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: /AI explanation · advisory/ })).toBeInTheDocument();
    unmount();
    renderPage(<CasePage />, { route: "/quarantine/1", path: "/quarantine/:caseId", role: "approver" });
    expect(await screen.findByRole("form", { name: /Release form/ })).toBeInTheDocument();
  });
});

describe("HeadOfficePage and RunsPage", () => {
  it("renders KPI tiles, chaos scorecard and the as-of result", async () => {
    const user = userEvent.setup();
    renderPage(<HeadOfficePage />);
    expect(await screen.findByText("Chain net published")).toBeInTheDocument();
    expect(await screen.findByText(/120\/120 faults handled/)).toBeInTheDocument();
    await user.type(screen.getByLabelText(/Figures as they stood at/), "2026-12-01T12:00");
    await user.click(screen.getByRole("button", { name: "Show" }));
    expect(await screen.findByTestId("as-of-result")).toHaveTextContent(/As of/);
  });

  it("shows runs, alerts and backfills, with the backfill form for admins only", async () => {
    const { unmount } = renderPage(<RunsPage />, { role: "viewer" });
    expect(await screen.findByRole("table", { name: "Pipeline runs" })).toBeInTheDocument();
    expect(await screen.findByRole("table", { name: "Alerts" })).toBeInTheDocument();
    expect(screen.getByText(/requires the admin role/)).toBeInTheDocument();
    unmount();
    renderPage(<RunsPage />, { role: "admin" });
    expect(await screen.findByRole("form", { name: /Start backfill/ })).toBeInTheDocument();
  });
});
