"""Deterministic evaluators: same input always gives the same score."""

from __future__ import annotations

import json
import re
from typing import Any, ClassVar, Literal

import jsonschema

from evalforge.core.models import MetricScore
from evalforge.errors import ConfigurationError
from evalforge.evaluators.base import EvalContext, Evaluator, expected_text

_MAX_REGEX_LEN = 1000


def _normalize(text: str, *, case_sensitive: bool, strip: bool, collapse_ws: bool) -> str:
    if strip:
        text = text.strip()
    if collapse_ws:
        text = re.sub(r"\s+", " ", text)
    return text if case_sensitive else text.lower()


def _compile(pattern: str, flags: int) -> re.Pattern[str]:
    if len(pattern) > _MAX_REGEX_LEN:
        raise ConfigurationError("regex pattern too long")
    try:
        return re.compile(pattern, flags)
    except re.error as exc:
        raise ConfigurationError(f"invalid regex '{pattern}': {exc}") from exc


def extract_json(text: str) -> Any:
    """Parse JSON from a response, tolerating a surrounding ```json fence."""
    stripped = text.strip()
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", stripped, re.DOTALL)
    if fence:
        stripped = fence.group(1)
    return json.loads(stripped)


class ExactMatch(Evaluator):
    type_name = "exact_match"

    def __init__(
        self,
        *,
        case_sensitive: bool = False,
        strip: bool = True,
        collapse_whitespace: bool = True,
        **kw: Any,
    ) -> None:
        super().__init__(**kw)
        self.case_sensitive = case_sensitive
        self.strip = strip
        self.collapse_whitespace = collapse_whitespace

    def params(self) -> dict[str, Any]:
        return {
            "case_sensitive": self.case_sensitive,
            "strip": self.strip,
            "collapse_whitespace": self.collapse_whitespace,
        }

    async def evaluate(self, ctx: EvalContext) -> MetricScore:
        expected = expected_text(ctx.case)
        if expected is None:
            return self.skipped("case has no textual expected_output")
        norm = {
            "case_sensitive": self.case_sensitive,
            "strip": self.strip,
            "collapse_ws": self.collapse_whitespace,
        }
        ok = _normalize(ctx.output, **norm) == _normalize(expected, **norm)
        return self.result(1.0 if ok else 0.0, reason=None if ok else "output != expected_output")


class Contains(Evaluator):
    """Output contains ``value`` (or the case's expected_output when value is omitted)."""

    type_name = "contains"

    def __init__(self, value: str | None = None, *, case_sensitive: bool = False, **kw: Any):
        super().__init__(**kw)
        self.value = value
        self.case_sensitive = case_sensitive

    def params(self) -> dict[str, Any]:
        return {"value": self.value, "case_sensitive": self.case_sensitive}

    async def evaluate(self, ctx: EvalContext) -> MetricScore:
        needle = self.value if self.value is not None else expected_text(ctx.case)
        if needle is None:
            return self.skipped("no value configured and case has no expected_output")
        hay, nee = (
            (ctx.output, needle) if self.case_sensitive else (ctx.output.lower(), needle.lower())
        )
        ok = nee in hay
        return self.result(1.0 if ok else 0.0, reason=None if ok else f"missing '{needle[:80]}'")


class RegexMatch(Evaluator):
    type_name = "regex"

    def __init__(
        self, pattern: str, *, must_match: bool = True, ignore_case: bool = True, **kw: Any
    ) -> None:
        super().__init__(**kw)
        self.pattern = pattern
        self.must_match = must_match
        self.ignore_case = ignore_case
        self._re = _compile(pattern, re.IGNORECASE if ignore_case else 0)

    def params(self) -> dict[str, Any]:
        return {
            "pattern": self.pattern,
            "must_match": self.must_match,
            "ignore_case": self.ignore_case,
        }

    async def evaluate(self, ctx: EvalContext) -> MetricScore:
        found = self._re.search(ctx.output) is not None
        ok = found if self.must_match else not found
        return self.result(
            1.0 if ok else 0.0,
            reason=None
            if ok
            else f"pattern {'not ' if self.must_match else ''}found: {self.pattern}",
        )


class JSONSchemaValid(Evaluator):
    type_name = "json_schema"

    def __init__(self, schema: dict[str, Any] | None = None, **kw: Any) -> None:
        super().__init__(**kw)
        self.schema = schema
        if schema is not None:
            try:
                jsonschema.Draft202012Validator.check_schema(schema)
            except jsonschema.SchemaError as exc:
                raise ConfigurationError(f"invalid JSON schema: {exc.message}") from exc

    def params(self) -> dict[str, Any]:
        return {"schema": self.schema}

    async def evaluate(self, ctx: EvalContext) -> MetricScore:
        schema = self.schema or ctx.case.metadata.get("json_schema")
        try:
            data = extract_json(ctx.output)
        except (json.JSONDecodeError, ValueError) as exc:
            return self.result(0.0, reason=f"output is not valid JSON: {exc}")
        if not schema:
            return self.result(1.0, reason="valid JSON (no schema supplied)")
        errors = sorted(jsonschema.Draft202012Validator(schema).iter_errors(data), key=str)
        if errors:
            msgs = [f"{'/'.join(map(str, e.path)) or '<root>'}: {e.message}" for e in errors[:5]]
            return self.result(0.0, reason="; ".join(msgs), details={"errors": msgs})
        return self.result(1.0)


class RequiredKeywords(Evaluator):
    """Score = fraction of keywords present (``mode='all'``) or 1/0 for ``mode='any'``."""

    type_name = "required_keywords"
    default_threshold = 1.0

    def __init__(
        self,
        keywords: list[str] | None = None,
        *,
        mode: Literal["all", "any"] = "all",
        case_sensitive: bool = False,
        **kw: Any,
    ) -> None:
        super().__init__(**kw)
        self.keywords = keywords
        self.mode = mode
        self.case_sensitive = case_sensitive

    def params(self) -> dict[str, Any]:
        return {"keywords": self.keywords, "mode": self.mode, "case_sensitive": self.case_sensitive}

    async def evaluate(self, ctx: EvalContext) -> MetricScore:
        keywords = self.keywords or ctx.case.metadata.get("required_keywords")
        if not keywords:
            return self.skipped("no keywords configured")
        text = ctx.output if self.case_sensitive else ctx.output.lower()
        present = [k for k in keywords if (k if self.case_sensitive else k.lower()) in text]
        missing = [k for k in keywords if k not in present]
        score = (1.0 if present else 0.0) if self.mode == "any" else len(present) / len(keywords)
        return self.result(
            score,
            reason=f"missing: {missing}" if missing else None,
            details={"present": present, "missing": missing},
        )


class LengthConstraint(Evaluator):
    type_name = "length"

    def __init__(
        self,
        *,
        min_length: int | None = None,
        max_length: int | None = None,
        unit: Literal["chars", "words"] = "chars",
        **kw: Any,
    ) -> None:
        super().__init__(**kw)
        if min_length is None and max_length is None:
            raise ConfigurationError("length evaluator needs min_length and/or max_length")
        self.min_length, self.max_length, self.unit = min_length, max_length, unit

    def params(self) -> dict[str, Any]:
        return {"min_length": self.min_length, "max_length": self.max_length, "unit": self.unit}

    async def evaluate(self, ctx: EvalContext) -> MetricScore:
        n = len(ctx.output.split()) if self.unit == "words" else len(ctx.output)
        too_short = self.min_length is not None and n < self.min_length
        too_long = self.max_length is not None and n > self.max_length
        ok = not (too_short or too_long)
        reason = None if ok else f"{n} {self.unit} outside [{self.min_length}, {self.max_length}]"
        return self.result(1.0 if ok else 0.0, reason=reason, details={"length": n})


class NotEmpty(Evaluator):
    type_name = "not_empty"

    async def evaluate(self, ctx: EvalContext) -> MetricScore:
        ok = bool(ctx.output.strip())
        return self.result(1.0 if ok else 0.0, reason=None if ok else "empty response")


class OutputFormat(Evaluator):
    """Validates coarse output formats without needing a schema."""

    type_name = "output_format"
    FORMATS: ClassVar[set[str]] = {
        "json",
        "json_object",
        "json_array",
        "number",
        "bullet_list",
        "single_line",
        "no_markdown",
    }

    def __init__(self, format: str, **kw: Any) -> None:
        super().__init__(**kw)
        if format not in self.FORMATS:
            raise ConfigurationError(
                f"unknown format '{format}'; choose from {sorted(self.FORMATS)}"
            )
        self.format = format

    def params(self) -> dict[str, Any]:
        return {"format": self.format}

    async def evaluate(self, ctx: EvalContext) -> MetricScore:
        out = ctx.output.strip()
        ok: bool
        if self.format.startswith("json"):
            try:
                data = extract_json(out)
            except (json.JSONDecodeError, ValueError):
                return self.result(0.0, reason="not valid JSON")
            ok = (
                self.format == "json"
                or (self.format == "json_object" and isinstance(data, dict))
                or (self.format == "json_array" and isinstance(data, list))
            )
        elif self.format == "number":
            ok = re.fullmatch(r"[-+]?\d+(?:[.,]\d+)?", out) is not None
        elif self.format == "bullet_list":
            lines = [ln for ln in out.splitlines() if ln.strip()]
            ok = bool(lines) and all(re.match(r"\s*([-*•]|\d+[.)])\s+", ln) for ln in lines)
        elif self.format == "single_line":
            ok = "\n" not in out
        else:  # no_markdown
            ok = re.search(r"(^#{1,6}\s|\*\*|```|^\s*[-*]\s)", out, re.MULTILINE) is None
        return self.result(1.0 if ok else 0.0, reason=None if ok else f"not {self.format}")
