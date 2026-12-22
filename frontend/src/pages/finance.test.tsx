import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { mockFinance } from "../api/mock/finance";
import { DATES, LATEST } from "../api/mock/data";
import { AppStateProvider } from "../state/appState";
import { AuthProvider } from "../state/auth";
import { renderPage } from "../test/render";
import { FinancePage } from "./FinancePage";
import { RestatementsPage } from "./RestatementsPage";
import { StorePage } from "./StorePage";
import { StoresPage } from "./StoresPage";
import { TillPage } from "./TillPage";

vi.mock("react-leaflet", () => ({
  MapContainer: ({ children }: { children: ReactNode }) => <div data-testid="map">{children}</div>,
  TileLayer: () => null,
  GeoJSON: () => null,
  CircleMarker: ({ children, eventHandlers }: { children: ReactNode; eventHandlers?: { click?: () => void } }) => (
    <div data-testid="marker" onClick={eventHandlers?.click}>
      {children}
    </div>
  ),
  Tooltip: ({ children }: { children: ReactNode }) => <div>{children}</div>,
}));

function Probe() {
  const l = useLocation();
  return <output data-testid="loc">{`${l.pathname}${l.search}`}</output>;
}

function renderApp(route: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  sessionStorage.setItem("posrecon.token", "mock.tester.viewer");
  return render(
    <QueryClientProvider client={qc}>
      <AuthProvider initialUser={{ username: "tester", role: "viewer" }}>
        <AppStateProvider>
          <MemoryRouter initialEntries={[route]}>
            <Probe />
            <Routes>
              <Route path="/stores" element={<StoresPage />} />
              <Route path="/stores/:store/:date" element={<StorePage />} />
              <Route path="/stores/:store/:date/tills/:till" element={<TillPage />} />
              <Route path="/finance" element={<FinancePage />} />
              <Route path="*" element={<p>elsewhere</p>} />
            </Routes>
          </MemoryRouter>
        </AppStateProvider>
      </AuthProvider>
    </QueryClientProvider>,
  );
}

describe("Finance mock API (stands in for the server-side maths)", () => {
  it("compares with the preceding period of equal length and never divides by zero", async () => {
    const hi = LATEST;
    const lo = DATES[DATES.length - 3] as string;
    const d = await mockFinance.getFinanceDashboard({ from: lo, to: hi }, "day");
    expect(d.previous.has_data).toBe(true);
    expect(d.kpis.net_sales.delta_label).toMatch(/^[+-]\d+\.\d%$/);
    const first = await mockFinance.getFinanceDashboard({}, "day");
    expect(first.previous.has_data).toBe(false);
    expect(first.kpis.net_sales.delta_pct10).toBeNull();
    expect(first.kpis.collected.total_paise).toBe(first.kpis.net_sales.value_paise);
  });
});

describe("FinancePage (Overview)", () => {
  it("shows the executive KPIs, trust and the quarantine banner", async () => {
    renderPage(<FinancePage />);
    expect(await screen.findByRole("heading", { name: "Overview" })).toBeInTheDocument();
    expect(await screen.findByText("Net sales", { selector: ".kpi2-label" })).toBeInTheDocument();
    for (const label of ["Collected", "Data trust", "Gross sales", "Returns", "Transactions", "Average basket", "Restatements"]) {
      expect(screen.getAllByText(label, { selector: ".kpi2-label" }).length).toBeGreaterThan(0);
    }
    expect(screen.getByRole("note")).toHaveTextContent(/held back/);
    expect(screen.getByRole("img", { name: /Cash .*Card .*UPI/ })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Review quarantine/ })).toBeInTheDocument();
    expect(screen.getByRole("grid", { name: /Reconciliation state by store and day/ })).toBeInTheDocument();
  });

  it("cross-filters the page when a region is clicked and clears it again", async () => {
    const user = userEvent.setup();
    renderPage(<FinancePage />);
    const regions = await screen.findByRole("list", { name: "Net sales by region" });
    await user.click(within(regions).getByRole("button", { name: /North/ }));
    const bar = await screen.findByRole("group", { name: "Active filters" });
    expect(bar).toHaveTextContent("Region: North");
    await user.click(within(bar).getByRole("button", { name: /Remove region filter/ }));
    expect(screen.queryByRole("group", { name: "Active filters" })).toBeNull();
  });

  it("offers a table twin for every chart", async () => {
    const user = userEvent.setup();
    renderPage(<FinancePage />);
    const card = (await screen.findByRole("figure", { name: "Collected by payment type" })) as HTMLElement;
    await user.click(within(card).getByRole("button", { name: "Table" }));
    expect(within(card).getByRole("table", { name: "Collected by payment type" })).toBeInTheDocument();
  });

  it("opens the tooltip on hover of a ranking row", async () => {
    const user = userEvent.setup();
    renderPage(<FinancePage />);
    const list = await screen.findByRole("list", { name: /stores by net sales/i });
    await user.hover(within(list).getAllByRole("button")[0] as HTMLElement);
    expect(await screen.findByTestId("chart-tooltip")).toHaveTextContent(/Average basket/);
  });
});

describe("Stores page keeps its place (navigation bug)", () => {
  it("returns to the same date, filters, view and selection after visiting a store and using the Stores breadcrumb", async () => {
    const user = userEvent.setup();
    const url = `/stores?date=${LATEST}&region=North&view=table&store=S008&sort=collected&dir=desc`;
    renderApp(url);
    const table = await screen.findByRole("table", { name: /Stores on/ });
    await user.click(within(table).getByRole("link", { name: /S008 Connaught Place/ }));
    expect(await screen.findByRole("heading", { name: /S008 Connaught Place/ })).toBeInTheDocument();
    expect(screen.getByTestId("loc").textContent).toBe(`/stores/S008/${LATEST}`);
    const crumbs = screen.getByRole("navigation", { name: "Breadcrumb" });
    expect(crumbs).toHaveTextContent(/Stores.*S008 Connaught Place.*2026/);
    await user.click(within(crumbs).getByRole("link", { name: "Stores" }));
    expect(await screen.findByRole("table", { name: /Stores on/ })).toBeInTheDocument();
    expect(screen.getByTestId("loc").textContent).toBe(url);
    expect(screen.getByLabelText("Region")).toHaveValue("North");
  });

  it("keeps the carried place through store, till and lineage pages and does not fall back to the overview", async () => {
    const user = userEvent.setup();
    const url = `/stores?date=${LATEST}&view=table&q=connaught`;
    renderApp(url);
    const table = await screen.findByRole("table", { name: /Stores on/ });
    await user.click(within(table).getByRole("link", { name: /S008/ }));
    await user.click(await screen.findByRole("link", { name: /Till T01/ }));
    const crumbs = await screen.findByRole("navigation", { name: "Breadcrumb" });
    expect(crumbs).toHaveTextContent(/Stores.*S008.*Till T01/);
    await user.click(within(crumbs).getByRole("link", { name: "Stores" }));
    expect(await screen.findByRole("table", { name: /Stores on/ })).toBeInTheDocument();
    expect(screen.getByTestId("loc").textContent).toBe(url);
  });

  it("sorts the table and selects a store into the side panel with an Open store-day button", async () => {
    const user = userEvent.setup();
    renderApp(`/stores?date=${LATEST}&view=table`);
    const table = await screen.findByRole("table", { name: /Stores on/ });
    await user.click(within(table).getByRole("button", { name: /Collected/ }));
    expect(screen.getByTestId("loc").textContent).toContain("sort=collected");
    await user.click(within(table).getAllByRole("row")[1] as HTMLElement);
    const side = screen.getByLabelText(/Needs attention and totals/);
    expect(within(side).getByRole("link", { name: "Open store-day" })).toBeInTheDocument();
    expect(within(side).getByText(/Collected on/)).toBeInTheDocument();
  });
});

describe("RestatementsPage", () => {
  it("shows summary KPIs, filters to HIGH severity and compares an as-of time with now", async () => {
    const user = userEvent.setup();
    renderPage(<RestatementsPage />);
    expect(await screen.findByText("FINAL days changed", { selector: ".kpi2-label" })).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Restatements" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "High only" }));
    expect(await screen.findByText(/Showing/)).toBeInTheDocument();
    await user.click(await screen.findByRole("button", { name: /Just before the latest restatement/ }));
    const result = await screen.findByTestId("as-of-result");
    expect(result).toHaveTextContent(/store-days differ from today/);
    expect(within(result).getByRole("table", { name: /compared with now/ })).toBeInTheDocument();
  });
});
