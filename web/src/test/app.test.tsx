import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { experiment, project, renderApp, result } from "./render";

const page = (items: unknown[]) => ({ items, total: items.length, offset: 0, limit: 200 });
const base = {
  "GET /health": { status: "ok", version: "0.1.0", auth_mode: "disabled", demo_mode: false, running_jobs: 0 },
  "GET /projects": [project],
};

beforeEach(() => localStorage.clear());
afterEach(() => vi.unstubAllGlobals());

describe("Overview", () => {
  it("renders backend numbers and a verdict strip per run", async () => {
    renderApp("/", {
      ...base,
      "GET /overview": { projects: 1, total_experiments: 1, average_pass_rate: 0.667, passing_cases: 2, failed_cases: 1, security_findings: 4, regression_cases: 0, estimated_total_cost_usd: 0.002, cost_is_estimate: true, recent_experiments: [] },
      "GET /experiments": page([experiment()]),
      "GET /experiments/e1/results": page([result("a", "pass"), result("b", "pass"), result("c", "fail")]),
    });
    expect(await screen.findByText("prompt v1")).toBeInTheDocument();
    expect(screen.getAllByText("66.7%").length).toBeGreaterThan(0);
    const strip = await screen.findByRole("img", { name: /3 cases, 2 passed, 1 failed/ });
    expect(within(strip).getAllByRole("button")).toHaveLength(3);
    expect(screen.getByText("gate failed")).toBeInTheDocument();
  });

  it("shows an actionable empty state with no projects", async () => {
    renderApp("/", { ...base, "GET /projects": [] });
    expect(await screen.findByText("No projects yet")).toBeInTheDocument();
    expect(await screen.findByText("evalforge demo")).toBeInTheDocument();
  });

  it("explains how to authenticate on 401", async () => {
    renderApp("/", { "GET /health": base["GET /health"], "GET /projects": () => new Response(JSON.stringify({ error: { message: "missing API key" } }), { status: 401, headers: { "content-type": "application/json" } }) });
    expect(await screen.findByText("This server needs an API key")).toBeInTheDocument();
  });
});

describe("Experiment detail", () => {
  it("labels score kinds, shows gate failures and filters results", async () => {
    const { calls } = renderApp("/experiments/e1", {
      ...base,
      "GET /experiments/e1": experiment(),
      "GET /experiments/e1/results": (url: URL) => page(url.searchParams.get("status") === "fail" ? [result("c", "fail", "wrong")] : [result("a", "pass"), result("c", "fail", "wrong")]),
    });
    expect(await screen.findByRole("heading", { name: "prompt v1" })).toBeInTheDocument();
    expect(screen.getAllByText("heuristic").length).toBeGreaterThan(0);
    expect(screen.getByText(/not verified facts/)).toBeInTheDocument();
    expect(screen.getByText(/minimum_pass_rate: 0.667 < 0.9/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Result"), { target: { value: "fail" } });
    await waitFor(() => expect(calls.some((c) => c.path.includes("status=fail"))).toBe(true));
  });

  it("shows real progress for running experiments", async () => {
    renderApp("/experiments/e1", {
      ...base,
      "GET /experiments/e1": experiment({ status: "running", completed_cases: 5, total_cases: 20, progress: 0.25, summary: null }),
      "GET /experiments/e1/results": page([]),
    });
    expect(await screen.findByText("5 of 20 cases evaluated")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Cancel run/ })).toBeInTheDocument();
  });
});

describe("Security Lab", () => {
  it("requires explicit authorisation before scanning", async () => {
    const { calls } = renderApp("/security", {
      ...base,
      "GET /security/suites": [{ suite: "prompt_injection", description: "d", version: "1", remediation: "r", tests: [{ id: "PI-001", title: "t", category: "prompt_injection", severity: "high", attack_description: "a" }] }],
      "GET /projects/p1": { ...project, providers: [], models: [{ name: "bot", provider: "m", model: "m", system_prompt: null, prompt_template: "", prompt_version: null, temperature: 0, max_tokens: 10, seed: null, pricing: null }] },
      "GET /security/scans": page([]),
      "POST /security/scans": { id: "s1", status: "queued" },
    });
    const run = await screen.findByRole("button", { name: /Run security scan/ });
    await waitFor(() => expect(screen.getByLabelText(/prompt injection/)).toBeChecked());
    expect(run).toBeDisabled();
    await userEvent.click(screen.getByLabelText(/I own this target/));
    expect(run).toBeEnabled();
    await userEvent.click(run);
    await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toMatchObject({ authorized: true, suites: ["prompt_injection"] }));
  });
});

describe("Navigation", () => {
  it("renders the grouped sidebar and a 404 page", async () => {
    renderApp("/does-not-exist", { ...base });
    expect(await screen.findByText("This page doesn't exist")).toBeInTheDocument();
    const nav = screen.getAllByRole("navigation", { name: "Main" })[0];
    for (const label of ["Overview", "Datasets", "Model Arena", "Experiments", "Regression Center", "Agent Inspector", "Security Lab", "Cost Analytics", "Settings"]) {
      expect(within(nav).getByRole("link", { name: label })).toBeInTheDocument();
    }
  });

  it("opens the mobile menu", async () => {
    renderApp("/does-not-exist", { ...base });
    await userEvent.click(await screen.findByRole("button", { name: "Open menu" }));
    expect(screen.getAllByRole("navigation", { name: "Main" }).length).toBe(2);
  });
});
