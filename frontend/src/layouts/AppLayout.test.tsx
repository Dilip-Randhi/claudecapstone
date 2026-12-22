import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { AppStateProvider } from "../state/appState";
import { AuthProvider } from "../state/auth";
import { AppLayout } from "./AppLayout";
import { areaOf } from "./areas";

function shell(route: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  sessionStorage.setItem("posrecon.token", "mock.tester.approver");
  return render(
    <QueryClientProvider client={qc}>
      <AuthProvider initialUser={{ username: "tester", role: "approver" }}>
        <AppStateProvider>
          <MemoryRouter initialEntries={[route]}>
            <Routes>
              <Route element={<AppLayout />}>
                <Route path="*" element={<p>content</p>} />
              </Route>
            </Routes>
          </MemoryRouter>
        </AppStateProvider>
      </AuthProvider>
    </QueryClientProvider>,
  );
}

describe("areaOf", () => {
  it.each([
    ["/finance", "finance"],
    ["/stores/S001/2026-12-01", "finance"],
    ["/quality/rules", "data"],
    ["/quarantine/3", "ops"],
    ["/runs", "ops"],
  ] as const)("maps %s to %s", (path, area) => expect(areaOf(path)).toBe(area));
});

describe("top navigation", () => {
  it("shows both product areas with Finance active and its sub-navigation", () => {
    shell("/stores");
    const areas = screen.getByRole("navigation", { name: "Product areas" });
    expect(within(areas).getByRole("link", { name: "Finance" })).toHaveAttribute("aria-current", "page");
    expect(within(areas).getByRole("link", { name: "Data Engineering" })).not.toHaveAttribute("aria-current");
    const sub = screen.getByRole("navigation", { name: "Finance pages" });
    expect(within(sub).getAllByRole("link").map((l) => l.textContent)).toEqual(["Overview", "Stores", "Restatements"]);
    expect(within(sub).getByRole("link", { name: "Stores" })).toHaveAttribute("aria-current", "page");
  });

  it("switches to the Data Engineering sub-navigation with its eleven pages", () => {
    shell("/quality/scores");
    const areas = screen.getByRole("navigation", { name: "Product areas" });
    expect(within(areas).getByRole("link", { name: "Data Engineering" })).toHaveAttribute("aria-current", "page");
    const sub = screen.getByRole("navigation", { name: "Data Engineering pages" });
    expect(within(sub).getAllByRole("link")).toHaveLength(11);
    expect(within(sub).getAllByRole("link").map((l) => l.textContent)).toEqual(["Health", "Ingestion", "Sources", "Datasets", "Profiling", "Quality scores", "Rules", "Trends", "Anomalies", "Pipeline", "Resilience"]);
    expect(within(sub).getByRole("link", { name: "Quality scores" })).toHaveAttribute("aria-current", "page");
    expect(within(sub).getByRole("link", { name: "Health" })).not.toHaveAttribute("aria-current");
  });

  it("keeps operations in the top bar with the open-case badge and no area active", async () => {
    shell("/quarantine");
    const ops = screen.getByRole("navigation", { name: "Operations" });
    expect(within(ops).getByRole("link", { name: /Quarantine/ })).toHaveAttribute("aria-current", "page");
    expect(await within(ops).findByLabelText(/\d+ open cases/)).toBeInTheDocument();
    expect(within(ops).getByRole("link", { name: /Runs & backfills/ })).toBeInTheDocument();
    const areas = screen.getByRole("navigation", { name: "Product areas" });
    expect(within(areas).queryByRole("link", { current: "page" })).toBeNull();
    expect(screen.queryByRole("navigation", { name: /pages$/ })).toBeNull();
  });
});
