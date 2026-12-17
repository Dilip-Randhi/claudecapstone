import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AppStateProvider } from "../state/appState";
import { AuthProvider } from "../state/auth";
import type { Role } from "../types/api";

export function renderPage(ui: ReactNode, opts: { route?: string; path?: string; role?: Role } = {}) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const role = opts.role ?? "viewer";
  // Mock-layer mutations read the token, so a signed-in session is simulated.
  sessionStorage.setItem("posrecon.token", `mock.tester.${role}`);
  return render(
    <QueryClientProvider client={qc}>
      <AuthProvider initialUser={{ username: "tester", role }}>
        <AppStateProvider>
          <MemoryRouter initialEntries={[opts.route ?? "/"]}>
            <Routes>
              <Route path={opts.path ?? "*"} element={ui} />
            </Routes>
          </MemoryRouter>
        </AppStateProvider>
      </AuthProvider>
    </QueryClientProvider>,
  );
}
