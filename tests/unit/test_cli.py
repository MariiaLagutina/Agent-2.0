"""Tests for the minimal benchmark command-line entry points."""

import json
from pathlib import Path

import pytest

from agent_smith.cli import run_cli


def test_mbpp_cli_loads_inputs_and_writes_fake_result(tmp_path: Path) -> None:
    task_file = tmp_path / "task.json"
    task_file.write_text(
        json.dumps(
            {
                "task_id": 7,
                "task_definition": "Add two values.",
                "function_definition": "def add(a, b):",
                "test_list": ["assert add(1, 2) == 3"],
            }
        ),
        encoding="utf-8",
    )
    config_file = tmp_path / "sandbox.json"
    config_file.write_text(
        json.dumps({"max_execution_time_seconds": 5}), encoding="utf-8"
    )
    output_file = tmp_path / "solution.json"

    exit_code = run_cli(
        "mbpp",
        [
            "--task-file",
            str(task_file),
            "--config-file",
            str(config_file),
            "--model-name",
            "fake-model",
            "--output",
            str(output_file),
        ],
    )

    result = json.loads(output_file.read_text(encoding="utf-8"))
    assert exit_code == 0
    assert result["task_id"] == "7"
    assert result["benchmark"] == "mbpp"
    assert result["success"] is False
    assert result["steps"][0]["model_name"] == "fake-model"
    assert "fake response" in result["steps"][0]["llm_output"].lower()


def test_cli_keeps_progress_on_stderr_and_json_on_stdout(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    task_file = tmp_path / "task.json"
    task_file.write_text(
        json.dumps(
            {
                "task_id": 7,
                "task_definition": "Add two values.",
                "function_definition": "def add(a, b):",
            }
        ),
        encoding="utf-8",
    )

    exit_code = run_cli("mbpp", ["--task-file", str(task_file)])

    captured = capsys.readouterr()
    result = json.loads(captured.out)
    assert exit_code == 0
    assert result["task_id"] == "7"
    assert "Waiting for model response..." in captured.err
    assert "Model request completed." in captured.err


def test_swebench_cli_reports_invalid_task_json(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    task_file = tmp_path / "task.json"
    task_file.write_text('{"instance_id": "incomplete"}', encoding="utf-8")

    exit_code = run_cli("swebench", ["--task-file", str(task_file)])

    captured = capsys.readouterr()
    assert exit_code == 2
    assert "Invalid input" in captured.err
    assert "problem_statement" in captured.err


def test_cli_reports_invalid_sandbox_configuration(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    task_file = tmp_path / "task.json"
    task_file.write_text(
        json.dumps(
            {
                "task_id": 7,
                "task_definition": "Add two values.",
                "function_definition": "def add(a, b):",
            }
        ),
        encoding="utf-8",
    )
    config_file = tmp_path / "sandbox.json"
    config_file.write_text('{"max_execution_time_seconds": "fast"}', encoding="utf-8")

    exit_code = run_cli(
        "mbpp",
        ["--task-file", str(task_file), "--config-file", str(config_file)],
    )

    captured = capsys.readouterr()
    assert exit_code == 2
    assert "Invalid data" in captured.err
    assert "max_execution_time_seconds" in captured.err


def test_cli_rejects_empty_model_name(tmp_path: Path) -> None:
    task_file = tmp_path / "task.json"

    with pytest.raises(SystemExit) as raised:
        run_cli("mbpp", ["--task-file", str(task_file), "--model-name", " "])

    assert raised.value.code == 2


def test_cli_reports_missing_task_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    task_file = tmp_path / "missing.json"

    exit_code = run_cli("mbpp", ["--task-file", str(task_file)])

    captured = capsys.readouterr()
    assert exit_code == 2
    assert "Invalid input" in captured.err
    assert str(task_file) in captured.err


def test_cli_reports_output_write_failure(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    task_file = tmp_path / "task.json"
    task_file.write_text(
        json.dumps(
            {
                "task_id": 1,
                "task_definition": "Do something.",
                "function_definition": "def solve():",
            }
        ),
        encoding="utf-8",
    )
    output_file = tmp_path / "missing" / "solution.json"

    exit_code = run_cli(
        "mbpp",
        ["--task-file", str(task_file), "--output", str(output_file)],
    )

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "Cannot write output file" in captured.err
