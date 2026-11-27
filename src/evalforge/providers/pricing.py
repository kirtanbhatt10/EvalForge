"""Cost estimation.

EvalForge ships NO built-in price list on purpose: provider prices change often and a
stale table would silently produce wrong numbers. Prices come from (in order):

1. ``ModelConfig.pricing`` on the model configuration,
2. a project ``pricing`` mapping (``{"<model id>": {input_per_million, output_per_million}}``),
3. zero, flagged as ``unpriced``.

All costs are labelled estimates everywhere they are displayed.
"""

from __future__ import annotations

from typing import Any

from evalforge.core.models import ModelConfig, ModelPricing, TokenUsage


def resolve_pricing(
    model: ModelConfig, project_pricing: dict[str, Any] | None = None
) -> ModelPricing | None:
    if model.pricing is not None:
        return model.pricing
    if project_pricing and model.model in project_pricing:
        return ModelPricing.model_validate(
            {"source": "project-config", **project_pricing[model.model]}
        )
    return None


def estimate_cost(pricing: ModelPricing | None, usage: TokenUsage) -> float:
    return pricing.estimate(usage) if pricing else 0.0
