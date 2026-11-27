import json

import pytest

from evalforge.datasets.io import (
    content_hash,
    dump_jsonl,
    load_dataset_file,
    parse_json,
    parse_jsonl,
    validate_cases,
)
from evalforge.errors import DatasetValidationError


def test_jsonl_roundtrip_and_hash_stability():
    text = (
        '{"id": "a", "input": {"prompt": "hi"}, "expected_output": "hello"}\n'
        '{"id": "b", "input": "shorthand prompt", "tags": ["x"]}\n'
    )
    cases = parse_jsonl(text)
    assert [c.id for c in cases] == ["a", "b"]
    assert cases[1].input == {"prompt": "shorthand prompt"}
    again = parse_jsonl(dump_jsonl(cases))
    assert content_hash(again) == content_hash(cases)


def test_jsonl_reports_line_numbers():
    with pytest.raises(DatasetValidationError) as exc:
        parse_jsonl('{"id": "a", "input": {}}\n{not json}\n')
    assert "line 2" in str(exc.value)


def test_validation_collects_all_errors():
    with pytest.raises(DatasetValidationError) as exc:
        validate_cases(
            [
                {"id": "a", "input": {"prompt": "x"}},
                {"id": "a", "input": {"prompt": "dupe"}},
                {"id": "c"},  # missing input
                "not-an-object",
                {"id": "d", "input": {}, "unknown_field": 1},
            ]
        )
    errors = exc.value.errors
    assert any("duplicate id 'a'" in e for e in errors)
    assert any("'input'" in e for e in errors)
    assert any("expected a JSON object" in e for e in errors)
    assert any("unknown_field" in e for e in errors)


def test_limits_enforced():
    with pytest.raises(DatasetValidationError, match="maximum"):
        validate_cases([{"input": {"p": i}} for i in range(5)], max_cases=3)
    with pytest.raises(DatasetValidationError) as exc:
        validate_cases([{"input": {"p": "x" * 2000}}], max_case_bytes=1000)
    assert "bytes" in str(exc.value)


def test_json_object_form_and_empty(tmp_path):
    assert len(parse_json(json.dumps({"cases": [{"input": {"prompt": "x"}}]}))) == 1
    with pytest.raises(DatasetValidationError, match="no test cases"):
        parse_json("[]")
    bad = tmp_path / "data.csv"
    bad.write_text("a,b")
    with pytest.raises(DatasetValidationError, match="Unsupported"):
        load_dataset_file(bad)


def test_imported_content_is_never_executed(tmp_path):
    marker = tmp_path / "pwned"
    payload = f"__import__('os').system('touch {marker}')"
    f = tmp_path / "evil.jsonl"
    f.write_text(json.dumps({"id": "x", "input": {"prompt": payload}, "expected_output": payload}))
    cases = load_dataset_file(f)
    assert cases[0].input["prompt"] == payload
    assert not marker.exists()
