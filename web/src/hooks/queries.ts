import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, qs } from "@/lib/api";
import type {
  CaseResult, CostPoint, Dataset, DatasetVersion, Experiment, Finding, Health, Meta, ModelCost,
  Overview, Page, Project, ProjectDetail, RegressionCase, RegressionReport, SecurityScan, SuiteInfo,
  TestCase, TraceDetail, TraceListItem, ApiKey, GateResult,
} from "@/lib/types";
import { useAppStore } from "@/stores/app";

const ACTIVE = new Set(["queued", "running"]);

export const useHealth = () =>
  useQuery({ queryKey: ["health"], queryFn: () => api<Health>("/health"), retry: false });

export const useMeta = () => useQuery({ queryKey: ["meta"], queryFn: () => api<Meta>("/meta") });

export const useProjects = () =>
  useQuery({ queryKey: ["projects"], queryFn: () => api<Project[]>("/projects") });

export const useProject = (id: string | null) =>
  useQuery({ queryKey: ["project", id], enabled: !!id, queryFn: () => api<ProjectDetail>(`/projects/${id}`) });

export const useOverview = (projectId: string | null) =>
  useQuery({
    queryKey: ["overview", projectId],
    queryFn: () => api<Overview>(`/overview${qs({ project_id: projectId })}`),
  });

export const useDatasets = (projectId: string | null) =>
  useQuery({
    queryKey: ["datasets", projectId], enabled: !!projectId,
    queryFn: () => api<Dataset[]>(`/datasets${qs({ project_id: projectId })}`),
  });

export const useDatasetVersions = (datasetId: string | null) =>
  useQuery({
    queryKey: ["dataset-versions", datasetId], enabled: !!datasetId,
    queryFn: () => api<DatasetVersion[]>(`/datasets/${datasetId}/versions`),
  });

export const useDatasetCases = (
  datasetId: string | null, p: { version?: number; offset: number; search?: string; tag?: string },
) =>
  useQuery({
    queryKey: ["dataset-cases", datasetId, p], enabled: !!datasetId,
    queryFn: () => api<Page<TestCase>>(`/datasets/${datasetId}/cases${qs({ ...p, limit: 25 })}`),
    placeholderData: (prev) => prev,
  });

export const useExperiments = (projectId: string | null, p: { status?: string; offset?: number; limit?: number } = {}) =>
  useQuery({
    queryKey: ["experiments", projectId, p], enabled: !!projectId,
    queryFn: () => api<Page<Experiment>>(`/experiments${qs({ project_id: projectId, limit: 50, ...p })}`),
    // Poll only while something is actually running so progress shown is real.
    refetchInterval: (q) => (q.state.data?.items.some((e) => ACTIVE.has(e.status)) ? 1000 : false),
  });

export const useExperiment = (id: string | undefined) =>
  useQuery({
    queryKey: ["experiment", id], enabled: !!id,
    queryFn: () => api<Experiment>(`/experiments/${id}`),
    refetchInterval: (q) => (q.state.data && ACTIVE.has(q.state.data.status) ? 800 : false),
  });

export const useResults = (id: string | undefined, p: { status?: string; search?: string; offset: number; limit?: number }) =>
  useQuery({
    queryKey: ["results", id, p], enabled: !!id,
    queryFn: () => api<Page<CaseResult>>(`/experiments/${id}/results${qs({ limit: 25, ...p })}`),
    placeholderData: (prev) => prev,
  });

/** All case statuses for the verdict strip (bounded to 1000 cells). */
export const useVerdicts = (id: string | undefined, enabled = true) =>
  useQuery({
    queryKey: ["verdicts", id], enabled: !!id && enabled,
    queryFn: async () => {
      const out: CaseResult[] = [];
      for (let offset = 0; offset < 1000; offset += 200) {
        const page = await api<Page<CaseResult>>(`/experiments/${id}/results${qs({ offset, limit: 200 })}`);
        out.push(...page.items);
        if (out.length >= page.total) break;
      }
      return out;
    },
  });

export const useCompare = (projectId: string | null, baseline?: string, candidate?: string) =>
  useQuery({
    queryKey: ["compare", projectId, baseline, candidate],
    enabled: !!projectId && !!baseline && !!candidate && baseline !== candidate,
    queryFn: () =>
      api<{ regression: RegressionReport; gates?: GateResult }>("/compare", {
        method: "POST", json: { project_id: projectId, baseline, candidate },
      }),
    retry: false,
  });

export const useSuites = () => useQuery({ queryKey: ["suites"], queryFn: () => api<SuiteInfo[]>("/security/suites") });

export const useScans = (projectId: string | null) =>
  useQuery({
    queryKey: ["scans", projectId], enabled: !!projectId,
    queryFn: () => api<Page<SecurityScan>>(`/security/scans${qs({ project_id: projectId })}`),
    refetchInterval: (q) => (q.state.data?.items.some((s) => ACTIVE.has(s.status)) ? 1000 : false),
  });

export const useFindings = (scanId: string | null, p: { severity?: string; result?: string; category?: string }) =>
  useQuery({
    queryKey: ["findings", scanId, p], enabled: !!scanId,
    queryFn: () => api<Finding[]>(`/security/findings${qs({ scan_id: scanId, ...p })}`),
  });

export const useTraces = (projectId: string | null, p: { status?: string; offset: number }) =>
  useQuery({
    queryKey: ["traces", projectId, p], enabled: !!projectId,
    queryFn: () => api<Page<TraceListItem>>(`/traces${qs({ project_id: projectId, limit: 50, ...p })}`),
  });

export const useTrace = (id: string | undefined) =>
  useQuery({ queryKey: ["trace", id], enabled: !!id, queryFn: () => api<TraceDetail>(`/traces/${id}`) });

export const useRegressionCases = (projectId: string | null) =>
  useQuery({
    queryKey: ["regressions", projectId], enabled: !!projectId,
    queryFn: () => api<{ suites: Record<string, number>; cases: RegressionCase[] }>(`/regressions${qs({ project_id: projectId })}`),
  });

export const useCosts = (projectId: string | null) =>
  useQuery({
    queryKey: ["costs", projectId],
    queryFn: () => api<{ series: CostPoint[]; by_model: ModelCost[]; note: string }>(`/analytics/costs${qs({ project_id: projectId })}`),
  });

export const useSettings = () =>
  useQuery({ queryKey: ["settings"], queryFn: () => api<Record<string, unknown>>("/settings") });

export const useApiKeys = (enabled: boolean) =>
  useQuery({ queryKey: ["api-keys"], enabled, queryFn: () => api<ApiKey[]>("/api-keys"), retry: false });

export function useInvalidate() {
  const qc = useQueryClient();
  return (...keys: string[]) => keys.forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
}

export function useApiMutation<TBody, TResult>(
  fn: (body: TBody) => Promise<TResult>, invalidate: string[] = [],
) {
  const inv = useInvalidate();
  return useMutation({ mutationFn: fn, onSuccess: () => inv(...invalidate) });
}

export const useCurrentProjectId = () => useAppStore((s) => s.projectId);
