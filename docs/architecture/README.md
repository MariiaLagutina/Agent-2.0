# Architecture

How the agent is built, who owns which part, and in which order to build it.
The reasons are in [adr/decisions.md](adr/decisions.md), the contracts in
[interfaces.md](interfaces.md).

## Overview

```text
 HOST (trusted)
 agent_mbpp / agent_swebench            command line, configuration, output file
        |
        v
 TaskStrategy <---- agent loop ----> LLMClient ----> provider API
                     |      |
                     |      +------> code extraction
                     v
                  Sandbox ---- MCP client ----> MCP server (own process)
                     |                               |
 --------------------|-------------------------------|------ no network below
 CONTAINERS          v                               v
 (untrusted)   worker: runs              task container: repository (SWE-bench)
               generated code            or test run of a candidate (MBPP)
```

One iteration:

1. The loop checks the remaining budget and calls the model.
2. Extraction turns the reply into Python code, whatever format the model used.
3. The sandbox runs the code. A tool call inside it travels from the worker to the
   host, through the MCP client to the server, and back.
4. The output becomes the next observation. If the code called `final_answer`, the loop
   stops and the result is written.

## Components

| Component | Responsible for | Not responsible for | Depends on |
|---|---|---|---|
| Entry points | Arguments, configuration, signals, writing the output | Solving | All of the below |
| Agent loop | Iterations, budget, history, metrics, recovery | Benchmark details, HTTP, Docker | Interfaces only |
| `TaskStrategy` | Prompts, limits, task setup and cleanup | Iterating | Interfaces, sandbox factory |
| `LLMClient` | Requests, retries, key rotation, usage | Prompts, parsing code | `httpx` |
| Extraction | Finding code, converting other tool-call formats | Running code | Nothing |
| `Sandbox` | Worker lifecycle, limits, tool relay, manual | Knowing our tools | Runtime, MCP client |
| Worker | Import, path and builtin rules; `final_answer` | Trusting its input | Standard library |
| Runtime | Starting and killing isolated processes | Python rules | Docker command line |
| MCP servers | The tools themselves | The agent and its loop | MCP SDK, runtime |

Dependencies point towards the interfaces. The loop never imports Docker, MCP or
`httpx`, so it can be tested with fakes. The MCP servers never import the loop, so
each tool can be used and tested alone.

## Repository structure

```text
src/
  agent_smith/
    __init__.py
    models.py          task, output, metrics and configuration models
    interfaces.py      the contracts in interfaces.md
    loop.py            agent loop and budget
    extraction.py
    config.py          .env and provider configuration
    llm/               client, key pool, adapters
    sandbox/           sandbox, worker, runtimes, manual, command line
    mcp_client.py
    tools/             tool logic, independent of MCP
  agent_mbpp/          entry point and MBPP strategy
    __init__.py
  agent_swebench/      entry point and SWE-bench strategy
    __init__.py
mcp_tools_mbpp.py      MCP servers: thin wrappers around agent_smith.tools
mcp_tools_swebench.py
sandbox_template.json
providers.json         URLs, models and names of key variables, never keys
.env.example
tests/
docs/
```

The three packages under `src/` are included in the `agent-smith` distribution.
The `uv_build` backend packages them; run `uv build` to produce the wheel and source
distribution. The `mcp_tools_*.py` files are standalone repository-root modules, not
packages.

Create a file only when the task that needs it starts.

## Agent loop

```text
open a sandbox and build the prompts
while budget remains:
    reply = model(history)
    code, notes = extract(reply)
    result = sandbox.execute(code), or an explanation that no code was found
    record the step
    if there is a final answer: stop
    append the reply and the observation to the history
    save a checkpoint
on infrastructure failure: restore the last checkpoint and retry the iteration
always: close everything and write the output
```

- **Recovery.** Checkpoints and the limit of three tries per iteration are a proposal
  that both developers still have to confirm ([D2](adr/decisions.md#d2-recovery)).
- **Budget.** Token limits are cumulative, and the whole history is sent again with
  every request. The loop therefore checks the remaining input before each call and
  passes the remaining output as the maximum. Reasoning tokens count too.
- **MBPP has the tightest input budget.** Keep its prompt, tool manual and observations
  very short. Measure this from the first run.
- **The model always knows what happened.** Say so explicitly when no code was found,
  malformed code was repaired, a limit was hit, variables were lost, output was cut,
  or an edit broke a file's syntax.
- **Stop sequences** end generation after a code block, so the model cannot invent its
  own observation. Extraction must accept a block without its closing fence.
- **Errors still produce an output file**, with the steps so far and an error message.

| Strategy | MBPP | SWE-bench |
|---|---|---|
| Setup | None beyond the sandbox | Start the task container |
| MCP server | `mcp_tools_mbpp.py` | `mcp_tools_swebench.py` |
| Answer | Function source code | Patch returned by the `get_patch` tool |
| Cleanup | Sandbox | Sandbox and task container |

## Sandbox lifecycle

```text
created -> ready -> executing -> ready ... -> closed
                       |  time or memory limit: restart worker, keep files
                       |  infrastructure failure: close, restore the last checkpoint
```

- **Start.** Create a unique container for each attempt, with networking disabled, all
  Linux capabilities dropped, privilege escalation disabled, and an explicit
  non-root user, memory limit and process limit. Do not pass environment variables or
  mount host paths or sockets into it. Send the worker its configuration and tool list.
- **Execute.** The host measures the time limit, so generated code cannot switch it off.
  The clock pauses during tool calls, which have their own timeouts.
- **Restart the worker.** Kill and start the same container. Scratch files must be on
  storage that survives this, so not on a temporary in-memory file system.
- **Checkpoint.** After each iteration, save the workspace files, including any on a
  volume or bind mount. To restore, start new containers with the saved files, then a new
  worker and MCP server. The snapshot mechanism is chosen when recovery is implemented
  ([D2](adr/decisions.md#d2-recovery)).
- **Close.** Safe to call twice. Containers and saved checkpoints carry the run ID. A `SIGTERM` handler removes them, because the process may be killed at its
  time limit.
- **Untrusted messages.** The host validates everything the worker sends and calls only
  tools from the discovered list.
- `KeyboardInterrupt` and `SystemExit` pass through to the loop, which shuts down
  cleanly. A general `except Exception` must not hide them.

The sandbox command line uses the same `Sandbox` class as the agent.

## LLM providers and keys

`providers.json` lists for each provider its base URL, adapter and key variable. The
first key uses the provider's usual name, and further keys add a number:
`OPENROUTER_API_KEY`, `OPENROUTER_API_KEY_2`, and so on. A provider URL given on the
command line selects the matching entry.

| Response | Reaction |
|---|---|
| Rate limit | Pause this key for the time the provider states; use the next key |
| Quota exhausted, key rejected | Drop this key for the run; use the next key |
| Timeout, connection or server error | Wait with increasing delays, then retry |
| Invalid request | Stop: repeating it cannot help |
| No usable key left | Wait if the time budget allows; otherwise fall back if enabled, or fail clearly |

- Every request counts in the metrics, including failed ones.
- No retry may run past the task's deadline.
- Keys never appear in logs, errors, output files, containers or the environment of MCP
  servers. Logs identify a key by its position only.
- Use free tiers only, and check that each provider's terms allow several keys.

## MCP integration

- The sandbox owns the MCP client and supports stdio and streamable HTTP.
- The SDK is asynchronous. The client hides this by running it in one background
  thread, so the rest of the code stays synchronous and easy to follow.
- At connection, the sandbox reads the server's tools, resources and prompts. Each tool
  becomes a Python function, with parameters in the order of its schema. Resources and
  prompts get helper functions.
- The manual in the system prompt is generated from the same data.
- `final_answer` belongs to the sandbox and is always present. A server tool with that
  name, or with an invalid Python name, gets a safe alternative name in the manual.
- A tool error becomes an exception in the generated code, so the agent can handle it.
- The SWE-bench tools work on a repository that is either local, at `TESTBED_PATH`, or
  in the task container. The tool logic is the same for both.

## Implementation order

Each row is one or more small Pull Requests, reviewed by the other developer.

**Step 0, together:** `models.py`, `interfaces.py`, packaging, and deterministic fakes
of `LLMClient` and `Sandbox`. `agent_smith.fakes.FakeLLMClient` and
`agent_smith.fakes.FakeSandbox` consume scripted replies, execution results and errors;
they need no provider credentials or Docker. After this merge both streams work
independently.

| Step | Stream A: agent | Stream B: sandbox and tools |
|---|---|---|
| 1 | LLM client: one adapter, one key, usage | Worker with `final_answer` and time limit, local runtime |
| 2 | Extraction of Python blocks | Docker runtime and essential sandbox restrictions, with tests |
| 3 | Loop and budget, using the fakes | MCP client over stdio, tool functions, manual |
| 4 | MBPP strategy and entry point | MBPP server with its test tool |

**Security gate.** The essential sandbox restrictions must be implemented and tested
before any code from a real model runs, so before milestone 1: imports, file paths,
builtins, network, time and memory. Until then, use only the fakes.

**Milestone 1: the agent solves one MBPP task end to end in Docker.** Integrate here
before adding anything else.

| Step | Stream A: agent | Stream B: sandbox and tools |
|---|---|---|
| 5 | Retries, key rotation, other tool-call formats | Wider escape tests for the sandbox |
| 6 | Checkpoint recovery and cleanup on signals | Sandbox command line, HTTP, unknown-server test |
| 7 | SWE-bench strategy and task container | SWE-bench file, search and execution tools |

**Milestone 2: the agent solves one SWE-bench task.** Then run several tasks of both
benchmarks, compare models, and write the benchmark report and the README together.
Tune tokens, models and prompts only after a milestone works.

If one stream finishes early, it takes the next step of the other. Both developers must
be able to change and explain either half.
