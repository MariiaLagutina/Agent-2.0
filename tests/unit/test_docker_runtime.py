"""Tests for Docker container isolation settings without requiring Docker."""

import subprocess
from collections.abc import Sequence
from typing import cast

import pytest

from agent_smith.interfaces import SandboxFailure
from agent_smith.sandbox.docker_runtime import DockerRuntime


class FakeDockerRunner:
    def __init__(self, *outputs: str) -> None:
        self.outputs = list(outputs)
        self.commands: list[tuple[str, ...]] = []

    def __call__(self, command: Sequence[str]) -> subprocess.CompletedProcess[str]:
        self.commands.append(tuple(command))
        return subprocess.CompletedProcess(
            args=list(command), returncode=0, stdout=self.outputs.pop(0), stderr=""
        )


def test_create_uses_isolation_limits_and_no_host_mounts() -> None:
    runner = FakeDockerRunner("container-id\n")

    container = DockerRuntime(runner).create(
        "python:3.10-slim", ("python", "-u", "worker.py")
    )

    command = runner.commands[0]
    assert command[:4] == ("docker", "run", "--detach", "--name")
    assert command[4] == container.name
    assert command[5:] == (
        "--network",
        "none",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges:true",
        "--user",
        "65532:65532",
        "--memory",
        "512m",
        "--pids-limit",
        "64",
        "python:3.10-slim",
        "python",
        "-u",
        "worker.py",
    )
    assert container.container_id == "container-id"
    assert not any(
        flag in command
        for flag in (
            "--env",
            "--env-file",
            "--mount",
            "--volume",
            "--privileged",
            "--publish",
        )
    )


def test_each_create_uses_a_unique_container_name() -> None:
    runner = FakeDockerRunner("first-id\n", "second-id\n")
    runtime = DockerRuntime(runner)

    first = runtime.create("python:3.10-slim", ("python", "worker.py"))
    second = runtime.create("python:3.10-slim", ("python", "worker.py"))

    assert first.name != second.name
    assert first.container_id == "first-id"
    assert second.container_id == "second-id"


def test_close_removes_container_once() -> None:
    runner = FakeDockerRunner("container-id\n", "container-id\n")
    container = DockerRuntime(runner).create(
        "python:3.10-slim", ("python", "worker.py")
    )

    container.close()
    container.close()

    assert runner.commands[1] == (
        "docker",
        "rm",
        "--force",
        "container-id",
    )
    assert len(runner.commands) == 2


@pytest.mark.parametrize(
    ("memory_mb", "process_limit"),
    [
        (0, 64),
        (True, 64),
        (512, -1),
        (512, 1.5),
    ],
)
def test_invalid_limits_do_not_invoke_docker(
    memory_mb: object, process_limit: object
) -> None:
    runner = FakeDockerRunner()

    with pytest.raises(ValueError):
        DockerRuntime(runner).create(
            "python:3.10-slim",
            ("python", "worker.py"),
            # The casts exercise invalid runtime values through the typed API.
            memory_mb=cast(int, memory_mb),
            process_limit=cast(int, process_limit),
        )

    assert runner.commands == []


def test_docker_failure_is_reported_as_sandbox_failure() -> None:
    def fail(command: Sequence[str]) -> subprocess.CompletedProcess[str]:
        raise subprocess.CalledProcessError(125, command)

    with pytest.raises(SandboxFailure, match="exit code 125"):
        DockerRuntime(fail).create("python:3.10-slim", ("python", "worker.py"))
