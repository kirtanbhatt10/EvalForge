import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { AppRoutes } from "@/App";

type Handler = (url: URL, init?: RequestInit) => unknown;

/** Render the real app against a fake API: `routes` maps "METHOD /path" to a response body. */
export function renderApp(path: string, routes: Record<string, unknown | Handler>) {
  const calls: { method: string; path: string; body?: unknown }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (input: string, init?: RequestInit) => {
    const url = new URL(input, "http://localhost");
    const method = init?.method ?? "GET";
    const key = `${method} ${url.pathname.replace("/api/v1", "")}`;
    calls.push({ method, path: url.pathname + url.search, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    const hit = routes[key];
    if (hit === undefined) return new Response(JSON.stringify({ error: { message: `no route ${key}` } }), { status: 404, headers: { "content-type": "application/json" } });
    const body = typeof hit === "function" ? (hit as Handler)(url, init) : hit;
    if (body instanceof Response) return body;
    return new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } });
  }));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const utils = render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}><AppRoutes /></MemoryRouter>
    </QueryClientProvider>,
  );
  return { ...utils, calls };
}

export const project = { id: "p1", slug: "demo", name: "Demo", description: "", environment: "demo", settings: {}, created_at: "2026-01-01T00:00:00", updated_at: "2026-01-01T00:00:00" };

export function experiment(over: Partial<Record<string, unknown>> = {}) {
  return {
    id: "e1", project_id: "p1", name: "prompt v1", kind: "evaluation", status: "completed", model_name: "support-v1",
    group_id: null, total_cases: 3, completed_cases: 3, progress: 1, error: null, gate_passed: false,
    gate_result: { passed: false, checks: [{ gate: "minimum_pass_rate", passed: false, actual: 0.67, limit: 0.9, message: "minimum_pass_rate: 0.667 < 0.9" }] },
    reproducibility: { dataset_name: "support", dataset_version: 1, dataset_hash: "abcdef123456", reproducibility: "exact", provider_type: "mock", evalforge_version: "0.1.0" },
    created_at: "2026-01-01T00:00:00", started_at: null, finished_at: null,
    summary: {
      total_cases: 3, passed: 2, failed: 1, errored: 0, needs_review: 0, pass_rate: 2 / 3,
      metrics: { exact_match: { name: "exact_match", kind: "deterministic", mean: 0.67, pass_rate: 0.67, count: 3, errors: 0 },
        answer_relevance: { name: "answer_relevance", kind: "heuristic", mean: 0.5, pass_rate: 0.5, count: 3, errors: 0 } },
      latency_p50_ms: 120, latency_p95_ms: 180, latency_mean_ms: 130, input_tokens: 30, output_tokens: 12,
      total_cost_usd: 0.002, judge_cost_usd: 0, cost_per_100_cases_usd: 0.07, retries: 0, cost_is_estimate: true,
    },
    ...over,
  };
}

export function result(case_id: string, status: string, output = "out") {
  return { case_id, status, input: { prompt: "q" }, expected_output: "a", output, error: null, error_type: null,
    metrics: [{ name: "exact_match", score: status === "pass" ? 1 : 0, status, kind: "deterministic", evaluator_version: "1", threshold: 1, reason: null, details: {}, cost_usd: 0 }],
    latency_ms: 120, usage: { input_tokens: 10, output_tokens: 4 }, cost_usd: 0.001, retries: 0, tags: [] };
}
