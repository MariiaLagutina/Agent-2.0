"""Tests of the task input and solution output models."""

import json
from datetime import datetime

import pytest
from pydantic import BaseModel, ValidationError

from agent_smith.models import (
    MBPPTaskInput,
    SolutionOutput,
    StepMetrics,
    SWEBenchTaskInput,
)

_MINIMAL_MBPP: dict[str, object] = {
    "task_id": 1,
    "task_definition": "Write a function that doubles a number.",
    "function_definition": "def double(x: int) -> int:",
}

_MINIMAL_SWEBENCH: dict[str, object] = {
    "instance_id": "django__django-12345",
    "problem_statement": "Fix queryset filtering.",
    "docker_image": "swebench/django:latest",
    "eval_script": "pytest tests/test_qs.py",
}

_MINIMAL_STEP: dict[str, object] = {
    "step": 1,
    "input_tokens": 100,
    "output_tokens": 50,
    "request_time_ms": 250.5,
}

_MINIMAL_SOLUTION: dict[str, object] = {
    "task_id": "1",
    "benchmark": "mbpp",
    "success": True,
    "solution": "def double(x: int) -> int:\n    return x * 2",
    "iterations": 1,
    "total_requests": 1,
    "total_input_tokens": 100,
    "total_output_tokens": 50,
    "total_time_seconds": 0.5,
}

_FULL_MBPP: dict[str, object] = {
    **_MINIMAL_MBPP,
    "test_imports": ["import math"],
    "test_list": ["assert double(2) == 4"],
}

_FULL_SWEBENCH: dict[str, object] = {
    **_MINIMAL_SWEBENCH,
    "hints_text": "Inspect sql/query.py",
    "repo": "django/django",
}

_FULL_STEP: dict[str, object] = {
    **_MINIMAL_STEP,
    "timestamp": "2026-01-15T10:30:00",
    "api_url": "https://api.example.com/v1",
    "model_name": "test-model",
    "llm_output": "```python\ndef double(x: int) -> int:\n    return x * 2\n```",
    "sandbox_input": "def double(x: int) -> int:\n    return x * 2",
    "sandbox_output": "all tests passed",
    "retries": 2,
}

_FULL_SOLUTION: dict[str, object] = {
    **_MINIMAL_SOLUTION,
    "steps": [_FULL_STEP],
    "system_prompt": "You are a coding agent.",
    "error": "timeout",
    "timestamp": "2026-01-15T10:30:05",
}

_REQUIRED_FIELD_CASES: list[tuple[type[BaseModel], dict[str, object], str]] = [
    (model_cls, minimal_data, field)
    for model_cls, minimal_data in (
        (MBPPTaskInput, _MINIMAL_MBPP),
        (SWEBenchTaskInput, _MINIMAL_SWEBENCH),
        (StepMetrics, _MINIMAL_STEP),
        (SolutionOutput, _MINIMAL_SOLUTION),
    )
    for field in minimal_data
]


@pytest.mark.parametrize(
    ("model_cls", "minimal_data", "expected_defaults"),
    [
        (MBPPTaskInput, _MINIMAL_MBPP, {"test_imports": [], "test_list": []}),
        (SWEBenchTaskInput, _MINIMAL_SWEBENCH, {"hints_text": "", "repo": ""}),
        (
            StepMetrics,
            _MINIMAL_STEP,
            {
                "api_url": "",
                "model_name": "",
                "llm_output": "",
                "sandbox_input": "",
                "sandbox_output": "",
                "retries": 0,
            },
        ),
        (
            SolutionOutput,
            _MINIMAL_SOLUTION,
            {"steps": [], "system_prompt": "", "error": None},
        ),
    ],
)
def test_minimal_valid_dict_applies_defaults(
    model_cls: type[BaseModel],
    minimal_data: dict[str, object],
    expected_defaults: dict[str, object],
) -> None:
    instance = model_cls.model_validate(minimal_data)
    dumped = instance.model_dump()
    for field, expected in (minimal_data | expected_defaults).items():
        assert dumped[field] == expected


@pytest.mark.parametrize(
    ("model_cls", "full_data"),
    [
        (MBPPTaskInput, _FULL_MBPP),
        (SWEBenchTaskInput, _FULL_SWEBENCH),
        (StepMetrics, _FULL_STEP),
        (SolutionOutput, _FULL_SOLUTION),
    ],
)
def test_full_valid_dict_keeps_all_values(
    model_cls: type[BaseModel],
    full_data: dict[str, object],
) -> None:
    assert set(full_data) == set(model_cls.model_fields)
    instance = model_cls.model_validate(full_data)
    assert instance.model_dump() == full_data


@pytest.mark.parametrize(
    ("model_cls", "minimal_data", "missing_field"),
    _REQUIRED_FIELD_CASES,
)
def test_missing_required_field_raises_validation_error(
    model_cls: type[BaseModel],
    minimal_data: dict[str, object],
    missing_field: str,
) -> None:
    payload = dict(minimal_data)
    del payload[missing_field]
    with pytest.raises(ValidationError):
        model_cls.model_validate(payload)


@pytest.mark.parametrize(
    ("model_cls", "base_data", "field", "bad_value"),
    [
        (MBPPTaskInput, _MINIMAL_MBPP, "task_id", "not-an-int"),
        (MBPPTaskInput, _MINIMAL_MBPP, "test_list", "assert double(2) == 4"),
        (MBPPTaskInput, _MINIMAL_MBPP, "task_definition", None),
        (SWEBenchTaskInput, _MINIMAL_SWEBENCH, "instance_id", ["django-1"]),
        (StepMetrics, _MINIMAL_STEP, "request_time_ms", "fast"),
        (StepMetrics, _MINIMAL_STEP, "retries", "many"),
        (SolutionOutput, _MINIMAL_SOLUTION, "success", "maybe"),
        (SolutionOutput, _MINIMAL_SOLUTION, "benchmark", None),
        (SolutionOutput, _MINIMAL_SOLUTION, "steps", [{"step": 1}]),
    ],
)
def test_invalid_field_value_raises_validation_error(
    model_cls: type[BaseModel],
    base_data: dict[str, object],
    field: str,
    bad_value: object,
) -> None:
    payload = {**base_data, field: bad_value}
    with pytest.raises(ValidationError):
        model_cls.model_validate(payload)


@pytest.mark.parametrize(
    ("model_cls", "minimal_data"),
    [
        (MBPPTaskInput, _MINIMAL_MBPP),
        (SWEBenchTaskInput, _MINIMAL_SWEBENCH),
    ],
)
def test_task_input_ignores_extra_unknown_keys(
    model_cls: type[BaseModel],
    minimal_data: dict[str, object],
) -> None:
    payload = {**minimal_data, "unknown_key": "ignored", "extra_count": 99}
    instance = model_cls.model_validate(payload)
    dumped = instance.model_dump()
    assert "unknown_key" not in dumped
    assert "extra_count" not in dumped
    assert not hasattr(instance, "unknown_key")
    assert not hasattr(instance, "extra_count")


@pytest.mark.parametrize(
    ("model_cls", "minimal_data"),
    [
        (StepMetrics, _MINIMAL_STEP),
        (SolutionOutput, _MINIMAL_SOLUTION),
    ],
)
def test_default_timestamp_is_valid_iso_string(
    model_cls: type[BaseModel],
    minimal_data: dict[str, object],
) -> None:
    instance = model_cls.model_validate(minimal_data)
    timestamp = instance.model_dump()["timestamp"]
    assert isinstance(timestamp, str)
    assert isinstance(datetime.fromisoformat(timestamp), datetime)


def test_default_lists_are_not_shared_between_instances() -> None:
    mbpp_a = MBPPTaskInput.model_validate(_MINIMAL_MBPP)
    mbpp_b = MBPPTaskInput.model_validate(_MINIMAL_MBPP)
    mbpp_a.test_imports.append("import os")
    mbpp_a.test_list.append("assert double(1) == 2")
    assert mbpp_b.test_imports == []
    assert mbpp_b.test_list == []

    sol_a = SolutionOutput.model_validate(_MINIMAL_SOLUTION)
    sol_b = SolutionOutput.model_validate(_MINIMAL_SOLUTION)
    sol_a.steps.append(StepMetrics.model_validate(_MINIMAL_STEP))
    assert sol_b.steps == []


def test_solution_output_json_round_trip() -> None:
    step_1 = StepMetrics.model_validate(_FULL_STEP)
    step_2 = StepMetrics.model_validate(
        {
            **_MINIMAL_STEP,
            "step": 2,
            "input_tokens": 200,
            "output_tokens": 60,
            "request_time_ms": 450.0,
            "timestamp": "2026-01-15T10:30:02",
        }
    )
    original = SolutionOutput.model_validate(
        {
            **_FULL_SOLUTION,
            "iterations": 2,
            "steps": [step_1.model_dump(), step_2.model_dump()],
        }
    )

    dumped_json = original.model_dump_json()
    restored = SolutionOutput.model_validate_json(dumped_json)
    assert restored == original
    assert len(restored.steps) == 2

    parsed: object = json.loads(dumped_json)
    assert isinstance(parsed, dict)
    assert set(parsed) == set(SolutionOutput.model_fields)


@pytest.mark.parametrize("error_value", [None, "max iterations reached"])
def test_solution_output_error_accepts_none_and_str(
    error_value: str | None,
) -> None:
    output = SolutionOutput.model_validate({**_MINIMAL_SOLUTION, "error": error_value})
    assert output.error == error_value


def test_mbpp_task_file_parses_from_json() -> None:
    text = json.dumps({**_FULL_MBPP, "task_id": 7})
    task = MBPPTaskInput.model_validate_json(text)
    assert task.task_id == 7
    assert task.test_list == ["assert double(2) == 4"]
