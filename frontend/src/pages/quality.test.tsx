import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { FilterBar } from "../components/FilterBar";
import { formatPct10 } from "../utils/format";
import { renderPage } from "../test/render";
import { AnomaliesPage } from "./AnomaliesPage";
import { DatasetsPage } from "./DatasetsPage";
import { FinancePage } from "./FinancePage";
import { PipelineHealthPage } from "./PipelineHealthPage";
import { ProfilingPage } from "./ProfilingPage";
import { QualityOverviewPage } from "./QualityOverviewPage";
import { RulesPage } from "./RulesPage";
import { ScoresPage } from "./ScoresPage";
import { SourcesPage } from "./SourcesPage";

describe("formatPct10", () => {
  it("shows integer tenths as a percentage without float maths", () => {
    expect(formatPct10(997)).toBe("99.7%");
    expect(formatPct10(1000)).toBe("100.0%");
    expect(formatPct10(5)).toBe("0.5%");
  });
});

describe("FilterBar", () => {
  it("offers only dates that have data, and the five groupings", async () => {
    renderPage(<FilterBar />);
    const from = screen.getByLabelText("From");
    await waitFor(() => expect(within(from).getAllByRole("option")).toHaveLength(3));
    expect(within(from).getAllByRole("option").map((o) => o.textContent)).toEqual(["2026-12-01", "2026-12-02", "2026-12-03"]);
    expect(within(screen.getByLabelText("Group by")).getAllByRole("option")).toHaveLength(5);
    expect(screen.getByLabelText("Source")).toBeDisabled();
  });

  it("never shows two period presets as selected, and hides windows that equal all data", async () => {
    renderPage(<FilterBar />);
    await waitFor(() => expect(within(screen.getByLabelText("From")).getAllByRole("option")).toHaveLength(3));
    // 3 days of data: "Last 3/7/30 days" all reach back to the first date, so only "All data" is offered.
    expect(screen.queryByRole("button", { name: /Last \d+ days/ })).toBeNull();
    const pressed = screen.getAllByRole("button", { pressed: true });
    expect(pressed.map((b) => b.textContent)).toEqual(["All data"]);
  });
});

describe("FinancePage", () => {
  it("shows clean figures, the tender split and the excluded store-days with a link to the issues", async () => {
    renderPage(<FinancePage />);
    expect(await screen.findByText(/store-days held back/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "See the issues" })).toHaveAttribute("href", "/quality/anomalies");
    expect(screen.getAllByText("Net sales").length).toBeGreaterThan(0);
    expect(screen.getByText("Show store-days")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /S003 2026-/ }).length).toBeGreaterThan(0);
    expect(screen.getAllByText("Cash").length).toBeGreaterThan(0);
  });
});

describe("QualityOverviewPage", () => {
  it("shows the health score, the issue counts and the six dimensions", async () => {
    renderPage(<QualityOverviewPage />);
    expect(await screen.findByText("Open anomalies")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /Health score 98.3 percent/ })).toBeInTheDocument();
    for (const d of ["Complete", "Consistent", "Valid", "Timely", "Unique", "Integrity"]) {
      expect(screen.getByRole("rowheader", { name: d })).toBeInTheDocument();
    }
  });
});

describe("Profiling, scores, rules, health, sources and datasets", () => {
  it("ProfilingPage shows tabs with field statistics, raw-vs-published counts and flags", async () => {
    const user = userEvent.setup();
    renderPage(<ProfilingPage />);
    expect(await screen.findByRole("tab", { name: "Statistical Profile" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText("net_sales")).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Data Description" }));
    expect(screen.getByText(/Lines in published \(clean\) store-days/)).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Data Quality Flags" }));
    expect(screen.getByText("E03")).toBeInTheDocument();
  });

  it("ScoresPage lists the six dimensions per store", async () => {
    renderPage(<ScoresPage />);
    expect(await screen.findByText(/S003 Banjara Hills/)).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Integrity" })).toBeInTheDocument();
  });

  it("RulesPage lists R01-R08 with violations", async () => {
    renderPage(<RulesPage />);
    expect(await screen.findByText(/R08 No open conflicts/)).toBeInTheDocument();
    expect(screen.getAllByRole("row")).toHaveLength(9);
  });

  it("PipelineHealthPage and SourcesPage show run and arrival figures", async () => {
    renderPage(<PipelineHealthPage />);
    expect(await screen.findByText("Run success rate")).toBeInTheDocument();
    expect(screen.getByText(/5 late of 144/)).toBeInTheDocument();
  });

  it("SourcesPage names the single till-file source", async () => {
    renderPage(<SourcesPage />);
    expect(await screen.findByText("POS till files")).toBeInTheDocument();
  });

  it("DatasetsPage lets the user pick a store as the dataset", async () => {
    const user = userEvent.setup();
    renderPage(<DatasetsPage />);
    const buttons = await screen.findAllByRole("button", { name: "Use this dataset" });
    const first = buttons[0];
    if (!first) throw new Error("no dataset rows");
    await user.click(first);
    expect(await screen.findByRole("button", { name: "Clear filter" })).toBeInTheDocument();
  });
});

describe("AnomaliesPage", () => {
  it("lists issues, filters by status and shows a detail panel with links", async () => {
    const user = userEvent.setup();
    renderPage(<AnomaliesPage />);
    expect(await screen.findByRole("button", { name: "Q-00002" })).toBeInTheDocument();
    expect(screen.getByText("Select an anomaly to see its details.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Q-00002" }));
    const side = screen.getByLabelText("Anomaly detail");
    expect(within(side).getByRole("link", { name: /quarantine case/ })).toHaveAttribute("href", "/quarantine/2");
    expect(within(side).getByRole("link", { name: /store-day/ })).toHaveAttribute("href", "/stores/S003/2026-12-02");
    await user.selectOptions(screen.getByLabelText("Status"), "OPEN");
    await waitFor(() => expect(screen.queryByRole("button", { name: "Q-00001" })).not.toBeInTheDocument());
    expect(screen.getByRole("button", { name: "Q-00002" })).toBeInTheDocument();
  });
});
