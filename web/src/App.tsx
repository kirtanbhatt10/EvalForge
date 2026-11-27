import { lazy, Suspense } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { Layout } from "@/components/Layout";
import { Loading } from "@/components/States";
import Overview from "@/pages/Overview";

const Projects = lazy(() => import("@/pages/Projects"));
const Datasets = lazy(() => import("@/pages/Datasets"));
const Arena = lazy(() => import("@/pages/Arena"));
const Experiments = lazy(() => import("@/pages/Experiments"));
const ExperimentDetail = lazy(() => import("@/pages/ExperimentDetail"));
const Regressions = lazy(() => import("@/pages/Regressions"));
const Agents = lazy(() => import("@/pages/Agents"));
const Security = lazy(() => import("@/pages/Security"));
const Costs = lazy(() => import("@/pages/Costs"));
const Settings = lazy(() => import("@/pages/Settings"));
const NotFound = lazy(() => import("@/pages/NotFound"));

export function AppRoutes() {
  return (
    <Suspense fallback={<Loading />}>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<Overview />} />
          <Route path="projects" element={<Projects />} />
          <Route path="datasets" element={<Datasets />} />
          <Route path="arena" element={<Arena />} />
          <Route path="experiments" element={<Experiments />} />
          <Route path="experiments/:id" element={<ExperimentDetail />} />
          <Route path="regressions" element={<Regressions />} />
          <Route path="agents" element={<Agents />} />
          <Route path="agents/:traceId" element={<Agents />} />
          <Route path="security" element={<Security />} />
          <Route path="costs" element={<Costs />} />
          <Route path="settings" element={<Settings />} />
          <Route path="*" element={<NotFound />} />
        </Route>
      </Routes>
    </Suspense>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AppRoutes />
    </BrowserRouter>
  );
}
