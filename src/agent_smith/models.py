"""Task input, sandbox configuration and solution output models.

The field names, types and defaults are fixed by the project requirements, because the
evaluation reads the task files and the output file with them. Do not rename or remove
fields; extra fields in task and configuration files are ignored.
"""

from datetime import datetime

from pydantic import BaseModel, Field


def _now_iso() -> str:
    return datetime.now().isoformat()


class MBPPTaskInput(BaseModel):
    """An MBPP task file given to the agent."""

    task_id: int
    task_definition: str
    function_definition: str
    test_imports: list[str] = Field(default_factory=list)
    test_list: list[str] = Field(default_factory=list)


class SWEBenchTaskInput(BaseModel):
    """A SWE-bench task file given to the agent, which must answer with a patch."""

    instance_id: str = Field(..., description="SWE-bench instance ID")
    problem_statement: str = Field(..., description="Issue text to resolve")
    docker_image: str = Field(..., description="Image of the task container")
    eval_script: str = Field(..., description="Script that evaluates a patch")
    hints_text: str = Field(default="", description="Optional hints, may be empty")
    repo: str = Field(default="", description="Repository name, such as owner/name")


class SandboxConfig(BaseModel):
    """Limits and allowlists of the sandbox, loaded from a JSON configuration file.

    Imports and directories not listed are blocked. An import entry ending in ``.*``
    also allows the module's submodules. Enforcing these rules is the sandbox's job.
    """

    authorized_imports: list[str] = Field(
        default_factory=lambda: [
            "math",
            "math.*",
            "collections",
            "collections.*",
            "itertools",
            "re",
            "json",
            "typing",
            "typing.*",
            "functools",
            "operator",
            "heapq",
            "bisect",
            "copy",
            "string",
            "random",
            "datetime",
            "datetime.*",
            "array",
            "cmath",
        ]
    )
    allowed_directories: list[str] = Field(
        default_factory=lambda: ["/testbed", "/tmp/agent"]
    )
    max_execution_time_seconds: int = 30
    max_memory_mb: int = 512


class StepMetrics(BaseModel):
    """One iteration of the agent: a model reply and, usually, a sandbox run.

    Text fields that do not apply to a step, such as the sandbox fields when no code
    was found, stay empty.
    """

    step: int = Field(..., description="Iteration number, starting at 1")
    input_tokens: int = Field(..., description="Input tokens of this step's request")
    output_tokens: int = Field(..., description="Output tokens of this step's reply")
    request_time_ms: float = Field(..., description="Duration of the LLM call in ms")
    timestamp: str = Field(
        default_factory=_now_iso, description="ISO 8601 time the step was recorded"
    )
    api_url: str = Field(default="", description="Base URL of the LLM API")
    model_name: str = Field(default="", description="Model that produced the reply")
    llm_output: str = Field(default="", description="Raw reply before extraction")
    sandbox_input: str = Field(default="", description="Code sent to the sandbox")
    sandbox_output: str = Field(default="", description="Result of the sandbox run")
    retries: int = Field(default=0, description="Failed LLM requests before the reply")


class SolutionOutput(BaseModel):
    """The output file of one task, in the format the evaluation expects."""

    task_id: str = Field(..., description="MBPP task ID as text, or SWE-bench ID")
    benchmark: str = Field(..., description="'mbpp' or 'swebench'")
    success: bool = Field(..., description="Whether the agent thinks it succeeded")
    solution: str = Field(..., description="Function source (MBPP) or patch")
    iterations: int = Field(..., description="Agent loop iterations used")
    total_requests: int = Field(..., description="LLM requests, including retries")
    total_input_tokens: int = Field(..., description="Input tokens of all steps")
    total_output_tokens: int = Field(..., description="Output tokens of all steps")
    total_time_seconds: float = Field(..., description="Wall-clock time of the run")
    steps: list[StepMetrics] = Field(
        default_factory=list, description="One entry per iteration"
    )
    system_prompt: str = Field(default="", description="Full system prompt sent")
    error: str | None = Field(default=None, description="Error if the agent failed")
    timestamp: str = Field(
        default_factory=_now_iso, description="ISO 8601 time the output was produced"
    )
