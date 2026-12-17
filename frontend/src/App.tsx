import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { ApiError } from "./api/client";
import { AppLayout } from "./layouts/AppLayout";
import { CasePage } from "./pages/CasePage";
import { HeadOfficePage } from "./pages/HeadOfficePage";
import { LineagePage } from "./pages/LineagePage";
import { LoginPage } from "./pages/LoginPage";
import { MapPage } from "./pages/MapPage";
import { QuarantinePage } from "./pages/QuarantinePage";
import { RunsPage } from "./pages/RunsPage";
import { StorePage } from "./pages/StorePage";
import { TillPage } from "./pages/TillPage";
import { AppStateProvider } from "./state/appState";
import { AuthProvider } from "./state/auth";

export function makeQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: (n, e) => !(e instanceof ApiError && e.status < 500) && n < 2,
        refetchOnWindowFocus: false,
      },
    },
  });
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={<AppLayout />}>
        <Route index element={<MapPage />} />
        <Route path="head-office" element={<HeadOfficePage />} />
        <Route path="stores/:store/:date" element={<StorePage />} />
        <Route path="stores/:store/:date/tills/:till" element={<TillPage />} />
        <Route path="lineage/:store/:date" element={<LineagePage />} />
        <Route path="quarantine" element={<QuarantinePage />} />
        <Route path="quarantine/:caseId" element={<CasePage />} />
        <Route path="runs" element={<RunsPage />} />
        <Route path="*" element={<p className="state">Page not found.</p>} />
      </Route>
    </Routes>
  );
}

const queryClient = makeQueryClient();

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <AppStateProvider>
          <BrowserRouter>
            <AppRoutes />
          </BrowserRouter>
        </AppStateProvider>
      </AuthProvider>
    </QueryClientProvider>
  );
}
