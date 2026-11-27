"""Example custom evaluator for EvalForge.

Referenced from config as ``{type: custom, target: evaluators/polite.py:score}``. Runs in a
sandboxed subprocess only when ``--allow-custom-evaluators`` is passed.
``ctx.output`` is the model response; ``ctx.case`` exposes the test case fields.
"""

RUDE = ("whatever", "obviously", "as i already said")


def score(ctx):
    text = ctx.output.lower()
    rude = [w for w in RUDE if w in text]
    return {
        "score": 0.0 if rude else 1.0,
        "reason": f"rude phrasing: {rude}" if rude else None,
        "details": {"checked": list(RUDE)},
    }
