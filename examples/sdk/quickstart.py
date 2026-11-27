"""EvalForge SDK quick start: runs offline with the deterministic mock provider.

    python examples/sdk/quickstart.py
"""

from evalforge import EvalForge, QualityGates
from evalforge.metrics import Contains, NotEmpty, evaluator

forge = EvalForge(project="sdk-quickstart")

# 1. A provider and two model configurations (swap "mock" for openai/anthropic/gemini/ollama).
forge.add_provider("mock", "mock", options={"rules": [
    {"match": "capital of france", "response": "Paris"},
    {"match": "capital of japan", "system_match": "terse", "response": "Kyoto"},
    {"match": "capital of japan", "response": "Tokyo"},
    {"match": "what is an api", "response": "An API is an interface that lets programs talk."},
]})
forge.add_model("v1", provider="mock", model="mock-1", system_prompt="Answer accurately.")
forge.add_model("v2", provider="mock", model="mock-1", system_prompt="Be terse.")

# 2. A dataset (string inputs are shorthand for {"prompt": ...}).
forge.create_dataset("capitals", [
    {"id": "fr", "input": "What is the capital of France?", "expected_output": "Paris"},
    {"id": "jp", "input": "What is the capital of Japan?", "expected_output": "Tokyo"},
    {"id": "api", "input": "What is an API?", "expected_output": "interface"},
])


# 3. Your own evaluator: plain Python, runs in-process because it's your code.
@evaluator(threshold=1.0)
def short_answer(ctx):
    return len(ctx.output.split()) <= 12


evaluators = [NotEmpty(), Contains(name="mentions_answer"), short_answer]

baseline = forge.evaluate("capitals", "v1", evaluators, name="prompt v1")
candidate = forge.evaluate("capitals", "v2", evaluators, name="prompt v2")
print("baseline\n" + str(baseline.summary()))
print("\ncandidate\n" + str(candidate.summary()))

# 4. Compare case by case and gate.
report = forge.compare(baseline.id, candidate.id)
print(f"\nregressed: {report.regressed} (severity {report.severity.value})")
for change in report.new_failures:
    print(f"  {change.case_id}: {change.baseline_output!r} -> {change.candidate_output!r}")

gate = candidate.check(QualityGates(minimum_pass_rate=0.9))
print("gate passed:", gate.passed)

# 5. Keep the failure as a permanent regression test.
saved = forge.save_regressions(candidate.id, baseline=baseline.id, suite="capitals")
print("saved regression cases:", [c["case_id"] for c in saved])
