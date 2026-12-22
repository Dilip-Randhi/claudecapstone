import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { mockApi } from "../api/mock";
import { ApiError } from "../api/client";
import { renderPage } from "../test/render";
import { IngestionPage } from "./IngestionPage";
import { QualityOverviewPage } from "./QualityOverviewPage";
import { ResiliencePage } from "./ResiliencePage";
import { RulesPage } from "./RulesPage";
import { PipelineHealthPage } from "./PipelineHealthPage";
import { MonitoringPage } from "./MonitoringPage";
import { signedTenths } from "../components/data/DataViz";

describe("Data health", () => {
  it("shows the score, severity split, rule pass rate, freshness and last run with drill-down links", async () => {
    renderPage(<QualityOverviewPage />);
    expect(await screen.findByText("Open anomalies")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /Health score 98.3 percent/ })).toBeInTheDocument();
    expect(screen.getByText("1 high")).toBeInTheDocument();
    expect(screen.getByText("Rule pass rate")).toBeInTheDocument();
    expect(screen.getByText("Freshness")).toBeInTheDocument();
    expect(screen.getByText("Last pipeline run")).toBeInTheDocument();
    expect(screen.getAllByRole("link").some((l) => l.getAttribute("href") === "/quality/rules")).toBe(true);
    expect(screen.getByRole("form", { name: "Trace a figure" })).toBeInTheDocument();
    for (const d of ["Complete", "Consistent", "Valid", "Timely", "Unique", "Integrity"]) {
      expect(screen.getByRole("rowheader", { name: d })).toBeInTheDocument();
    }
  });
});

describe("IngestionPage", () => {
  it("shows duplicates, truncated and rejected counts, filters files and opens the inspector", async () => {
    const user = userEvent.setup();
    renderPage(<IngestionPage />);
    expect(await screen.findByText("Replays ignored")).toBeInTheDocument();
    expect(screen.getByText("Truncated files")).toBeInTheDocument();
    expect(screen.getByText("Rejected files")).toBeInTheDocument();
    expect(await screen.findByRole("table", { name: "Received files" })).toBeInTheDocument();
    expect(screen.getAllByRole("row", { name: /Inspect POS_/ })).toHaveLength(3);
    await user.click(screen.getByRole("button", { name: "Truncated" }));
    await waitFor(() => expect(screen.getAllByRole("row", { name: /Inspect POS_/ })).toHaveLength(1));
    await user.click(screen.getByRole("row", { name: /Inspect POS_S001_T02/ }));
    const panel = await screen.findByLabelText("File detail");
    expect(within(panel).getByText(/cannot be proven/)).toBeInTheDocument();
    await user.click(within(panel).getByRole("button", { name: "Close file detail" }));
    expect(screen.queryByLabelText("File detail")).toBeNull();
  });

  it("filters by reject reason and offers the chart as a table", async () => {
    const user = userEvent.setup();
    renderPage(<IngestionPage />);
    await user.click(await screen.findByRole("button", { name: /F03/ }));
    await waitFor(() => expect(screen.getAllByRole("row", { name: /Inspect POS_/ })).toHaveLength(1));
    const group = screen.getByRole("group", { name: "Files received per day view" });
    await user.click(within(group).getByRole("button", { name: "Table" }));
    expect(await screen.findByRole("table", { name: "Files received per day" })).toBeInTheDocument();
  });
});

describe("RulesPage matrix", () => {
  it("renders a heatmap per day and switches to per store", async () => {
    const user = userEvent.setup();
    renderPage(<RulesPage />);
    const heat = await screen.findByRole("group", { name: "Rule violations heatmap" });
    expect(within(heat).getAllByRole("img").length).toBe(24);
    await user.click(screen.getByRole("button", { name: "By store" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /S003 Banjara Hills/ })).toBeInTheDocument());
    expect(screen.getByRole("img", { name: /S003 Banjara Hills, R08 Rule 8: 3 violations of 12 checks/ })).toBeInTheDocument();
  });
});

describe("Pipeline and Trends", () => {
  it("shows run reliability, alerts and backfills", async () => {
    renderPage(<PipelineHealthPage />);
    expect(await screen.findByText("Run success rate")).toBeInTheDocument();
    expect(await screen.findByRole("table", { name: "Latest alerts" })).toBeInTheDocument();
  });

  it("charts quality over time with a table twin", async () => {
    renderPage(<MonitoringPage />);
    expect(await screen.findByText("Rule pass rate and on-time files")).toBeInTheDocument();
    expect(screen.getByText("Store-day outcomes")).toBeInTheDocument();
  });
});

describe("ResiliencePage", () => {
  it("shows the scorecard with fault types and the naive comparison", async () => {
    renderPage(<ResiliencePage />);
    expect(await screen.findByText(/Every injected fault was handled correctly/)).toBeInTheDocument();
    expect(screen.getByText("Against a naive loader")).toBeInTheDocument();
    expect(screen.getByText("Truncated file")).toBeInTheDocument();
  });

  it("explains how to create the scorecard when none exists", async () => {
    const spy = vi.spyOn(mockApi, "getChaos").mockRejectedValue(new ApiError({ type: "not-found", title: "Not found", status: 404, detail: "no chaos scorecard yet" }));
    renderPage(<ResiliencePage />);
    expect(await screen.findByText("No resilience scorecard yet")).toBeInTheDocument();
    expect(screen.getByText(/python -m eval.chaos/)).toBeInTheDocument();
    spy.mockRestore();
  });
});

describe("signedTenths", () => {
  it("formats integer tenths without float maths", () => {
    expect(signedTenths(-15)).toBe("-1.5");
    expect(signedTenths(7)).toBe("+0.7");
    expect(signedTenths(0)).toBe("0.0");
  });
});
