import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { ApiError } from "./api/client";
import { AppLayout } from "./layouts/AppLayout";
import { AnomaliesPage } from "./pages/AnomaliesPage";
import { CasePage } from "./pages/CasePage";
import { DatasetsPage } from "./pages/DatasetsPage";
import { FinancePage } from "./pages/FinancePage";
import { IngestionPage } from "./pages/IngestionPage";
import { LineagePage } from "./pages/LineagePage";
import { LoginPage } from "./pages/LoginPage";
import { MonitoringPage } from "./pages/MonitoringPage";
import { PipelineHealthPage } from "./pages/PipelineHealthPage";
import { ProfilingPage } from "./pages/ProfilingPage";
import { QualityOverviewPage } from "./pages/QualityOverviewPage";
import { QuarantinePage } from "./pages/QuarantinePage";
import { RestatementsPage } from "./pages/RestatementsPage";
import { ResiliencePage } from "./pages/ResiliencePage";
import { RulesPage } from "./pages/RulesPage";
import { RunsPage } from "./pages/RunsPage";
import { ScoresPage } from "./pages/ScoresPage";
import { SourcesPage } from "./pages/SourcesPage";
import { StorePage } from "./pages/StorePage";
import { StoresPage } from "./pages/StoresPage";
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
        <Route index element={<Navigate to="/finance" replace />} />
        <Route path="finance" element={<FinancePage />} />
        <Route path="map" element={<Navigate to="/stores" replace />} />
        <Route path="quality" element={<QualityOverviewPage />} />
        <Route path="quality/sources" element={<SourcesPage />} />
        <Route path="quality/datasets" element={<DatasetsPage />} />
        <Route path="quality/profiling" element={<ProfilingPage />} />
        <Route path="quality/scores" element={<ScoresPage />} />
        <Route path="quality/rules" element={<RulesPage />} />
        <Route path="quality/monitoring" element={<MonitoringPage />} />
        <Route path="quality/anomalies" element={<AnomaliesPage />} />
        <Route path="quality/health" element={<PipelineHealthPage />} />
        <Route path="head-office" element={<Navigate to="/finance" replace />} />
        <Route path="stores" element={<StoresPage />} />
        <Route path="restatements" element={<RestatementsPage />} />
        <Route path="quality/ingestion" element={<IngestionPage />} />
        <Route path="quality/resilience" element={<ResiliencePage />} />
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
