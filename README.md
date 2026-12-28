*This project has been created as part of the 42 curriculum by mlagutin, spostica.*

# Agent Smith

## Description

Agent Smith will be an autonomous agent that solves programming tasks. A language model
writes Python code, the code runs in an isolated sandbox, and the agent uses the result
to decide what to do next until the task is solved.

It targets two benchmarks: MBPP, with short Python problems, and SWE-bench, with real
bugs in open-source projects. The agent loop and the sandbox are our own code, without
an agent framework.

## Project status

**Stage: Collaborative Development.** The installable application package scaffold is
available, but the agent runtime is not implemented yet.

| Part | Status |
|---|---|
| Development environment, Git hooks and CI | Available |
| Python application packages | Scaffolded |
| Architecture and shared interfaces | Documented, not implemented |
| Sandbox, MCP servers and agent loop | Planned |
| MBPP and SWE-bench agents | Planned |
| Model benchmark report | Planned |

## Instructions

Requirements: Bash, Git and [uv](https://docs.astral.sh/uv/), which also
installs Python 3.10 if it is missing.

```bash
git clone https://github.com/MariiaLagutina/Agent-2.0.git
cd Agent-2.0
scripts/setup.sh
```

The setup script installs the locked development tools and the Git hooks.

### Development commands

| Command | Purpose |
|---|---|
| `scripts/setup.sh` | Prepare the environment; safe to run again |
| `scripts/check.sh` | Run every check |
| `scripts/check.sh lint format` | Run only the named checks: `confidentiality`, `lint`, `format`, `types`, `tests` |
| `uv build` | Build the source distribution and wheel |
| `uv run --locked ruff check --fix .` | Fix lint findings |
| `uv run --locked ruff format .` | Format the code |

### Docker environment verification

Verified locally on 2026-12-28:

- Docker version: `Docker version 28.3.0, build 38b7060`
- Smoke test: `docker run --rm hello-world`
- Result: Passed; the container printed “Hello from Docker!”
- No generated benchmark or agent code was executed.

### Minimal CLI smoke run

The benchmark modules currently provide a CLI smoke run that validates the task and
optional sandbox configuration, then calls the deterministic fake LLM once. It does not
solve the task; its output is marked unsuccessful to make that clear.

```bash
uv run python -m agent_mbpp --task-file task.json --model-name mock
uv run python -m agent_swebench --task-file task.json --config-file sandbox.json \
  --model-name mock --output solution.json
```

Use `--help` for the available options. Invalid input exits with status 2; an output
file write failure exits with status 1.

## Documentation

- [Architecture](docs/architecture/README.md): components, repository structure and
  implementation order
- [Architecture decisions](docs/architecture/adr/decisions.md): what we decided and why,
  and the open points
- [Shared interfaces](docs/architecture/interfaces.md): contracts between the components
- [Configuration](docs/configuration.md): LLM provider, model, timeout and API keys
- [Contributing](CONTRIBUTING.md): the workflow for both developers
- [Engineering workflow](docs/project-management/README.md): task planning, change
  requests, bugs, decisions and session handoffs

## Resources

- [Model Context Protocol](https://modelcontextprotocol.io/) and its
  [Python SDK](https://github.com/modelcontextprotocol/python-sdk)
- [SWE-bench](https://www.swebench.com/)
- [Program Synthesis with Large Language Models](https://arxiv.org/abs/2108.07732), the
  paper that introduced MBPP
- [uv documentation](https://docs.astral.sh/uv/)

### AI usage

AI tools helped to write the development infrastructure, its tests and the architecture
documents, and to run checks. Both developers agreed on the architecture decisions, and
a developer reviews every change before it is merged.

## License

[MIT](LICENSE)
