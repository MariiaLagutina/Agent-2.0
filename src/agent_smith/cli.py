"""Shared command-line plumbing for the benchmark entry points."""

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Literal, TypeVar

from pydantic import BaseModel, ValidationError

from agent_smith.config import ConfigError, load_llm_config
from agent_smith.fakes import FakeLLMClient
from agent_smith.interfaces import LLMError, LLMReply, Message
from agent_smith.models import (
    MBPPTaskInput,
    SandboxConfig,
    SolutionOutput,
    StepMetrics,
    SWEBenchTaskInput,
)
from agent_smith.progress import ProgressLLMClient

ModelT = TypeVar("ModelT", bound=BaseModel)


class InputValidationError(Exception):
    """A task or sandbox configuration file could not be validated."""


def run_cli(
    benchmark: Literal["mbpp", "swebench"], argv: list[str] | None = None
) -> int:
    """Load a task and config, exercise the fake LLM, and write a smoke result."""
    parser = argparse.ArgumentParser(
        description=f"Run the {benchmark} CLI with the deterministic fake LLM."
    )
    parser.add_argument("--task-file", type=Path, required=True)
    parser.add_argument("--config-file", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--model-name", type=_model_name)
    arguments = parser.parse_args(argv)

    try:
        if benchmark == "mbpp":
            task: MBPPTaskInput | SWEBenchTaskInput = _load_model(
                arguments.task_file, MBPPTaskInput
            )
        else:
            task = _load_model(arguments.task_file, SWEBenchTaskInput)
        sandbox_config = (
            _load_model(arguments.config_file, SandboxConfig)
            if arguments.config_file is not None
            else SandboxConfig()
        )
        llm_config = load_llm_config(provider="mock", model=arguments.model_name)
    except (InputValidationError, OSError, UnicodeDecodeError) as error:
        print(f"Invalid input: {error}", file=sys.stderr)
        return 2
    except ConfigError as error:
        print(f"Invalid model configuration: {error}", file=sys.stderr)
        return 2

    task_id, task_description = _task_details(task)
    prompt = json.dumps(
        {
            "task": task.model_dump(mode="json"),
            "sandbox_config": sandbox_config.model_dump(mode="json"),
            "model": llm_config.model,
        }
    )
    fake_reply = LLMReply(
        text="Deterministic fake response; no task solution was generated.",
        input_tokens=0,
        output_tokens=0,
        request_time_ms=0.0,
        retries=0,
        api_url="fake://llm",
        model_name=llm_config.model,
    )
    client = ProgressLLMClient(FakeLLMClient([fake_reply]))
    try:
        reply = client.complete(
            [Message("user", f"{task_description}\n{prompt}")],
            max_output_tokens=1,
            stop=(),
            deadline=time.monotonic() + 1.0,
        )
    except LLMError:
        return 1

    result = SolutionOutput(
        task_id=task_id,
        benchmark=benchmark,
        success=False,
        solution="",
        iterations=1,
        total_requests=1,
        total_input_tokens=reply.input_tokens,
        total_output_tokens=reply.output_tokens,
        total_time_seconds=reply.request_time_ms / 1000,
        steps=[
            StepMetrics(
                step=1,
                input_tokens=reply.input_tokens,
                output_tokens=reply.output_tokens,
                request_time_ms=reply.request_time_ms,
                api_url=reply.api_url,
                model_name=reply.model_name,
                llm_output=reply.text,
            )
        ],
        error="Fake LLM smoke run only; agent execution is not implemented.",
    )
    output = result.model_dump_json(indent=2) + "\n"
    if arguments.output is None:
        sys.stdout.write(output)
        return 0

    try:
        arguments.output.write_text(output, encoding="utf-8")
    except OSError as error:
        print(f"Cannot write output file {arguments.output}: {error}", file=sys.stderr)
        return 1
    print(f"Wrote fake {benchmark} result for task {task_id} to {arguments.output}")
    return 0


def _load_model(path: Path, model: type[ModelT]) -> ModelT:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise InputValidationError(
            f"Invalid JSON in {path} (line {error.lineno}, column {error.colno}): "
            f"{error.msg}"
        ) from None
    try:
        return model.model_validate(data)
    except ValidationError as error:
        locations = "; ".join(
            f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}"
            for item in error.errors()
        )
        raise InputValidationError(f"Invalid data in {path}: {locations}") from None


def _task_details(task: MBPPTaskInput | SWEBenchTaskInput) -> tuple[str, str]:
    if isinstance(task, MBPPTaskInput):
        return str(task.task_id), task.task_definition
    return task.instance_id, task.problem_statement


def _model_name(value: str) -> str:
    name = value.strip()
    if not name:
        raise argparse.ArgumentTypeError("model name cannot be empty")
    return name
