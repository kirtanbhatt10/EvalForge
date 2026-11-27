"""Dataset import/export and validation.

Imported content is treated strictly as data: it is parsed with ``json`` only and
validated against :class:`~evalforge.core.models.TestCase`. Nothing is ever evaluated
or executed.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from evalforge.core.models import TestCase
from evalforge.errors import DatasetValidationError

DEFAULT_MAX_CASES = 50_000
DEFAULT_MAX_CASE_BYTES = 256 * 1024


def _format_validation_error(where: str, exc: ValidationError) -> list[str]:
    out = []
    for err in exc.errors():
        loc = ".".join(str(p) for p in err["loc"]) or "<root>"
        out.append(f"{where}: field '{loc}': {err['msg']}")
    return out


def validate_cases(
    raw_cases: Iterable[Any],
    *,
    max_cases: int = DEFAULT_MAX_CASES,
    max_case_bytes: int = DEFAULT_MAX_CASE_BYTES,
    location: str = "case",
) -> list[TestCase]:
    """Validate raw dicts into TestCases, collecting *all* errors before failing."""
    cases: list[TestCase] = []
    errors: list[str] = []
    seen: set[str] = set()
    for index, raw in enumerate(raw_cases, start=1):
        where = f"{location} {index}"
        if index > max_cases:
            errors.append(f"dataset exceeds the maximum of {max_cases} cases")
            break
        if not isinstance(raw, dict):
            errors.append(f"{where}: expected a JSON object, got {type(raw).__name__}")
            continue
        size = len(json.dumps(raw, default=str))
        if size > max_case_bytes:
            errors.append(f"{where}: case is {size} bytes (limit {max_case_bytes})")
            continue
        data = dict(raw)
        if "input" in data and isinstance(data["input"], str):
            data["input"] = {"prompt": data["input"]}  # friendly shorthand
        if "id" not in data:
            data["id"] = f"case_{index:05d}"
        try:
            case = TestCase.model_validate(data)
        except ValidationError as exc:
            errors.extend(_format_validation_error(where, exc))
            continue
        if case.id in seen:
            errors.append(f"{where}: duplicate id '{case.id}'")
            continue
        seen.add(case.id)
        cases.append(case)
    if errors:
        raise DatasetValidationError(
            f"Dataset validation failed with {len(errors)} error(s)", errors
        )
    if not cases:
        raise DatasetValidationError("Dataset contains no test cases")
    return cases


def parse_jsonl(text: str, **limits: Any) -> list[TestCase]:
    raw: list[Any] = []
    errors: list[str] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("//"):
            continue
        try:
            raw.append(json.loads(stripped))
        except json.JSONDecodeError as exc:
            errors.append(f"line {lineno}: invalid JSON ({exc.msg} at column {exc.colno})")
    if errors:
        raise DatasetValidationError("Could not parse JSONL", errors)
    return validate_cases(raw, location="record", **limits)


def parse_json(text: str, **limits: Any) -> list[TestCase]:
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise DatasetValidationError(
            "Could not parse JSON", [f"line {exc.lineno}, column {exc.colno}: {exc.msg}"]
        ) from exc
    if isinstance(data, dict):
        data = data.get("cases", data.get("test_cases"))
    if not isinstance(data, list):
        raise DatasetValidationError(
            "JSON dataset must be a list of cases or an object with a 'cases' list"
        )
    return validate_cases(data, **limits)


def load_dataset_file(path: str | Path, **limits: Any) -> list[TestCase]:
    p = Path(path)
    if not p.is_file():
        raise DatasetValidationError(f"Dataset file not found: {p}")
    text = p.read_text(encoding="utf-8")
    if p.suffix.lower() == ".jsonl":
        return parse_jsonl(text, **limits)
    if p.suffix.lower() == ".json":
        return parse_json(text, **limits)
    raise DatasetValidationError(f"Unsupported dataset format '{p.suffix}' (use .json or .jsonl)")


def dump_jsonl(cases: Iterable[TestCase]) -> str:
    return "".join(json.dumps(c.model_dump(mode="json"), ensure_ascii=False) + "\n" for c in cases)


def dump_json(cases: Iterable[TestCase]) -> str:
    return json.dumps([c.model_dump(mode="json") for c in cases], indent=2, ensure_ascii=False)


def content_hash(cases: Iterable[TestCase]) -> str:
    """Stable hash over canonical case JSON; identical content gives identical versions."""
    h = hashlib.sha256()
    for case in cases:
        h.update(json.dumps(case.model_dump(mode="json"), sort_keys=True).encode())
        h.update(b"\n")
    return h.hexdigest()
