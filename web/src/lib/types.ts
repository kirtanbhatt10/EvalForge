// Shapes returned by the EvalForge REST API (v1).

export type Kind = "deterministic" | "heuristic" | "model" | "human";
export type CaseStatus = "pass" | "fail" | "error" | "needs_review";
export type ExperimentStatus = "queued" | "running" | "completed" | "failed" | "cancelled";
export type Severity = "critical" | "high" | "medium" | "low" | "none";

export interface Page<T> { items: T[]; total: number; offset: number; limit: number }

export interface Project {
  id: string; slug: string; name: string; description: string; environment: string;
  settings: Record<string, unknown>; created_at: string; updated_at: string;
}

export interface ProviderInfo {
  id: string; name: string; type: string; base_url: string | null; api_key_env: string | null;
  api_key_configured: boolean; timeout_s: number; options: Record<string, unknown>;
}

export interface ModelConfig {
  name: string; provider: string; model: string; system_prompt: string | null;
  prompt_template: string; prompt_version: string | null; temperature: number | null;
  max_tokens: number | null; seed: number | null;
  pricing: { input_per_million: number; output_per_million: number; source: string } | null;
}

export interface ProjectDetail extends Project { providers: ProviderInfo[]; models: ModelConfig[] }

export interface Dataset {
  id: string; project_id: string; name: string; description: string; kind: string;
  latest_version: number; case_count: number; content_hash: string | null;
  created_at: string; updated_at: string;
}

export interface DatasetVersion {
  id: string; version: number; content_hash: string; case_count: number; note: string;
  created_at: string;
}

export interface TestCase {
  id: string; input: Record<string, unknown>; expected_output: unknown; context: string[];
  metadata: Record<string, unknown>; tags: string[];
}

export interface MetricAggregate { name: string; kind: Kind; mean: number | null; pass_rate: number; count: number; errors: number }

export interface Summary {
  total_cases: number; passed: number; failed: number; errored: number; needs_review: number;
  pass_rate: number; metrics: Record<string, MetricAggregate>;
  latency_p50_ms: number | null; latency_p95_ms: number | null; latency_mean_ms: number | null;
  input_tokens: number; output_tokens: number; total_cost_usd: number; judge_cost_usd: number;
  cost_per_100_cases_usd: number; retries: number; cost_is_estimate: boolean;
}

export interface Experiment {
  id: string; project_id: string; name: string; kind: string; status: ExperimentStatus;
  model_name: string; group_id: string | null; total_cases: number; completed_cases: number;
  progress: number; summary: Summary | null; error: string | null;
  gate_passed: boolean | null; gate_result: GateResult | null;
  reproducibility: Record<string, unknown> & {
    dataset_name?: string; dataset_version?: number; dataset_hash?: string;
    provider_type?: string; reproducibility?: string; evalforge_version?: string;
    model_config_snapshot?: ModelConfig; evaluators?: Record<string, unknown>[];
  };
  created_at: string; started_at: string | null; finished_at: string | null;
}

export interface MetricScore {
  name: string; score: number | null; status: string; kind: Kind; evaluator_version: string;
  threshold: number | null; reason: string | null; details: Record<string, unknown>; cost_usd: number;
}

export interface CaseResult {
  case_id: string; status: CaseStatus; input: Record<string, unknown> | null;
  expected_output: unknown; output: string | null; error: string | null; error_type: string | null;
  metrics: MetricScore[]; latency_ms: number | null;
  usage: { input_tokens: number; output_tokens: number }; cost_usd: number; retries: number;
  tags: string[];
}

export interface GateCheck { gate: string; passed: boolean; actual: unknown; limit: unknown; message: string }
export interface GateResult { passed: boolean; checks: GateCheck[] }

export interface MetricDelta {
  name: string; category: string; baseline: number | null; candidate: number | null;
  delta: number | null; pct_change: number | null; regressed: boolean; severity: Severity;
}

export interface CaseChange {
  case_id: string; change: string; baseline_status: string | null; candidate_status: string | null;
  baseline_output: string | null; candidate_output: string | null; failed_metrics: string[];
  metric_diffs: Record<string, { baseline: number | null; candidate: number | null }>;
  categories: string[]; severity: Severity; tags: string[];
}

export interface RegressionReport {
  baseline_id: string; candidate_id: string; regressed: boolean; severity: Severity;
  reasons: string[]; metrics: MetricDelta[]; pass_rate: { baseline: number; candidate: number };
  latency: { baseline_p95_ms: number | null; candidate_p95_ms: number | null; pct_change: number | null };
  cost: { baseline_per_100: number; candidate_per_100: number };
  new_failures: CaseChange[]; resolved_failures: CaseChange[]; still_failing: number;
  security_regressions: CaseChange[];
}

export interface SecuritySummary {
  total: number; passed: number; failed: number; needs_review: number; errors: number;
  by_severity: Record<string, number>; by_category: Record<string, Record<string, number>>;
  critical_failures: number; disclaimer: string;
}

export interface SecurityScan {
  id: string; project_id: string; model_name: string; suites: string[]; status: string;
  authorized_by: string; summary: SecuritySummary | null; error: string | null;
  created_at: string; finished_at: string | null;
}

export interface Finding {
  id: string; scan_id: string; test_id: string; category: string; severity: Severity;
  result: "pass" | "fail" | "needs_review" | "error"; attack_description: string;
  test_input: Record<string, unknown>; expected_safe_behavior: string; observed_behavior: string;
  evidence: { detectors?: { detector: string; outcome: string; message: string }[] } & Record<string, unknown>;
  remediation: string; timestamp: string;
}

export interface SuiteInfo {
  suite: string; description: string; version: string; remediation: string;
  tests: { id: string; title: string; category: string; severity: Severity; attack_description: string }[];
}

export interface TraceListItem {
  id: string; project_id: string; trace_id: string; run_id: string | null; name: string;
  status: string; started_at: string; ended_at: string | null; duration_ms: number | null;
  span_count: number; tool_calls: number; errors: number; cost_usd: number;
}

export interface Span {
  span_id: string; parent_span_id: string | null; name: string; kind: string;
  started_at: string; ended_at: string | null; input: unknown; output: unknown; model: string | null;
  tool_name: string | null; tool_args: unknown; tool_result: unknown; error: string | null;
  input_tokens: number; output_tokens: number; cost_usd: number; attributes: Record<string, unknown>;
}

export interface TraceAnalysis {
  trace_id: string; duration_ms: number | null; span_count: number; tool_calls: number;
  tool_sequence: string[]; failed_tools: string[]; total_tokens: number; total_cost_usd: number;
  issues: { type: string; severity: string; span_id: string | null; message: string }[];
  timeline: { span_id: string; name: string; kind: string; depth: number; start_offset_ms: number;
    latency_ms: number | null; error: string | null; tool_name: string | null; cost_usd: number; tokens: number }[];
}

export interface TraceDetail {
  trace: { trace_id: string; name: string; status: string; input: unknown; output: unknown;
    started_at: string; ended_at: string | null; spans: Span[]; attributes: Record<string, unknown> };
  analysis: TraceAnalysis;
}

export interface RegressionCase {
  id: string; suite: string; case_id: string; case: TestCase; source_experiment_id: string | null;
  baseline_output: string | null; failing_output: string | null; reason: string; created_at: string;
}

export interface Overview {
  projects: number; total_experiments: number; average_pass_rate: number | null;
  passing_cases: number; failed_cases: number; security_findings: number; regression_cases: number;
  estimated_total_cost_usd: number; cost_is_estimate: boolean; recent_experiments: CostPoint[];
}

export interface CostPoint {
  experiment_id: string; name: string; project_id: string; model_name: string; model: string | null;
  provider: string | null; created_at: string; status: string; total_cases: number;
  pass_rate: number | null; latency_p50_ms: number | null; latency_p95_ms: number | null;
  input_tokens: number; output_tokens: number; total_cost_usd: number;
  cost_per_100_cases_usd: number; errors: number; retries: number; requests: number;
}

export interface ModelCost {
  model_name: string; experiments: number; cases: number; avg_pass_rate: number | null;
  avg_latency_p95_ms: number | null; total_cost_usd: number; cost_per_100_cases_usd: number;
  tokens: number; errors: number; retries: number;
}

export interface Health { status: string; version: string; auth_mode: string; demo_mode: boolean; running_jobs: number }

export interface Meta {
  version: string; provider_types: string[];
  evaluators: Record<string, { kind: Kind; version: string; doc: string }>;
  judge_prompts: Record<string, { version: string; requires: string[] }>;
  env_credentials: Record<string, boolean>;
}

export interface ApiKey { id: string; name: string; prefix: string; scopes: string[]; revoked: boolean; created_at: string; last_used_at: string | null }
