"""Create and remove isolated Docker containers for untrusted code."""

import subprocess
from collections.abc import Callable, Sequence
from uuid import uuid4

from agent_smith.interfaces import SandboxFailure

CommandRunner = Callable[[Sequence[str]], subprocess.CompletedProcess[str]]


def _run_docker(command: Sequence[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, capture_output=True, check=True, text=True)


def _run_command(
    runner: CommandRunner, command: Sequence[str], action: str
) -> subprocess.CompletedProcess[str]:
    try:
        return runner(command)
    except subprocess.CalledProcessError as error:
        raise SandboxFailure(
            f"Docker failed to {action} container (exit code {error.returncode})."
        ) from error
    except OSError as error:
        raise SandboxFailure(
            f"Could not run Docker to {action} container: "
            f"{error.strerror or type(error).__name__}."
        ) from error


class DockerContainer:
    """A created container that can be removed safely and repeatedly."""

    def __init__(self, container_id: str, name: str, runner: CommandRunner) -> None:
        self.container_id = container_id
        self.name = name
        self._runner = runner
        self._closed = False

    def close(self) -> None:
        """Remove the container; a failed removal can be retried."""
        if self._closed:
            return
        _run_command(
            self._runner,
            ("docker", "rm", "--force", self.container_id),
            "remove",
        )
        self._closed = True


class DockerRuntime:
    """Create unique containers with fixed isolation settings."""

    def __init__(self, runner: CommandRunner | None = None) -> None:
        self._runner = _run_docker if runner is None else runner

    def create(
        self,
        image: str,
        command: Sequence[str],
        *,
        memory_mb: int = 512,
        process_limit: int = 64,
    ) -> DockerContainer:
        """Create and start one restricted container for a single attempt."""
        if not image.strip() or image.startswith("-"):
            raise ValueError("image must be a non-empty Docker image reference")
        if isinstance(command, str) or not command:
            raise ValueError("command must contain at least one argument")
        if any(not isinstance(part, str) for part in command):
            raise ValueError("command arguments must be strings")
        _validate_positive_limit("memory_mb", memory_mb)
        _validate_positive_limit("process_limit", process_limit)

        name = f"agent-smith-{uuid4().hex}"
        result = _run_command(
            self._runner,
            (
                "docker",
                "run",
                "--detach",
                "--name",
                name,
                "--network",
                "none",
                "--cap-drop",
                "ALL",
                "--security-opt",
                "no-new-privileges:true",
                "--user",
                "65532:65532",
                "--memory",
                f"{memory_mb}m",
                "--pids-limit",
                str(process_limit),
                image,
                *command,
            ),
            "create",
        )
        container_id = result.stdout.strip()
        if not container_id:
            raise SandboxFailure("Docker created no container ID.")
        return DockerContainer(container_id, name, self._runner)


def _validate_positive_limit(name: str, value: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer")
