# Architecture decision records

Decisions D1–D9. The [architecture](../README.md) describes the resulting system, and
the [interfaces](../interfaces.md) the contracts between its parts.

| Record | Status |
|---|---|
| [D1: One persistent sandbox per task attempt](#d1-one-persistent-sandbox-per-task-attempt) | Agreed |
| [D2: Recovery](#d2-recovery) | Agreed; **checkpoints and three-attempt limit pending confirmation** |
| [D3: Docker placement](#d3-docker-placement) | Agreed |
| [D4: MCP integration](#d4-mcp-integration) | Agreed, corrected to meet the requirements |
| [D5: LLM client](#d5-llm-client) | Agreed |
| [D6: Retry and fallback](#d6-retry-and-fallback) | Agreed |
| [D7: Configuration and API keys](#d7-configuration-and-api-keys) | Agreed, corrected to meet the requirements |
| [D8: Agent loop](#d8-agent-loop) | Agreed |
| [D9: Test isolation](#d9-test-isolation) | Agreed |

Both developers agreed on the decisions. Points marked **Proposed** fill gaps in that
agreement. Use them as the working default until the matching
[open point](#open-points) is closed. Changing a decision needs a discussion between
both developers.

## D1: One persistent sandbox per task attempt

**Decision.** The sandbox lives for a whole task attempt, and its workspace survives
between agent iterations. Only an infrastructure failure replaces it ([D2](#d2-recovery)).

**Rationale.** The agent builds on earlier results without spending tokens and time to
repeat them.

**Consequences.**

- The sandbox holds state, so every task needs a clean start and a reliable cleanup.
- Proposed: the workspace means both files and Python variables. If code must be killed
  for time or memory, only the Python worker restarts. Files stay, variables are lost,
  and the agent is told so.

## D2: Recovery

**Decision.** After an infrastructure failure, recreate the sandbox. Errors in the
agent's code and failing tests are normal observations: they go back to the agent and
never cause a recreation.

**Proposed strategy, pending confirmation.** Recover from a checkpoint instead of
restarting the whole task. This replaces the full restart accepted in the first
agreement, so both developers must confirm it before recovery is implemented.

1. Save a checkpoint before the first iteration and after each completed one. An
   iteration is complete when its observation is recorded, even if the code failed.
2. If iteration N hits an infrastructure failure, restore the checkpoint of iteration
   N-1 and retry iteration N.
3. Try an iteration at most three times, including the first try. A failed restore also
   uses up a try. After the third failure, stop and write the output with an error.

| Saved in a checkpoint | How |
|---|---|
| Workspace files | Snapshot; the mechanism is chosen when recovery is implemented |
| Conversation and tool results | The message history, which contains every observation |
| Iteration number and budget usage | Copied from the loop |

**Rationale.** A late failure in a long task would otherwise waste most of its tokens and
time.

**Consequences.**

- Budgets never go back. After a restore, the loop keeps its current time, token and
  iteration totals; the saved usage only documents the checkpoint.
- Python variables are not saved. The agent is told that they were lost.
- Proposed: a retry runs the code already received from the model again, so it costs no
  tokens and is not a new iteration. If that code needs a lost variable, the agent sees
  the error together with the explanation.
- `docker commit` is one way to take the snapshot, but it does not include mounted
  volumes. If the workspace uses a volume or bind mount, its contents must be saved
  separately.
- Only the latest checkpoint is kept, and cleanup must remove it. A crash of the
  application itself is not recovered.
- Each snapshot takes time from the task. Measure it in the first version.

| Event | Reaction |
|---|---|
| Exception, blocked import or path, failing test, tool error | Observation |
| Code timeout or memory limit | Restart the worker, then observation |
| Container died, worker protocol broken, MCP server lost, snapshot failed | Restore the last checkpoint |
| LLM request failed | Retry in the LLM client ([D6](#d6-retry-and-fallback)), never a restore |

## D3: Docker placement

**Decision.** The application runs on the host and orchestrates separate Docker
containers for untrusted code.

**Rationale.** Restrictions written in Python can be escaped, so the container is what
protects the host. Keeping the application outside also keeps API keys away from
generated code.

**Consequences.**

- Both developers need Docker to run the agent with a real model.
- The import, path, builtin, time and memory restrictions are still implemented in our
  own code with the standard library. Docker is a second layer, not a replacement.
- No container has network access.
- Proposed: generated code runs in a stock Python 3.10 image, with the worker mounted
  read-only, so there is no image to build. The SWE-bench repository stays in its own
  task container, which the agent reaches only through MCP tools.
- Proposed: a local-process runtime exists for automated tests and for interactive use
  by a developer. It must be requested explicitly. If Docker is missing, the program
  stops with a clear message and never falls back silently.

## D4: MCP integration

**Decision.** Use the official Python MCP SDK and write our own MCP servers: one for
MBPP and one for SWE-bench.

**Correction.** The first agreement preferred existing MCP servers. The project
requirements allow the agent to use only our own.

**Rationale.** The SDK handles the protocol, so we write only the tools. Our own servers
meet the requirements and stay easy to explain.

**Consequences.**

- We implement and test every mandatory tool ourselves.
- Third-party servers are used only to test that the sandbox works with a server it has
  never seen. Nothing in the sandbox may depend on the names of our own tools.

## D5: LLM client

**Decision.** One common interface with small provider adapters on top of `httpx`.

**Rationale.** Changing the provider must not affect the agent loop, and a small adapter
is easier to understand than a separate SDK for each provider.

**Consequences.**

- We handle errors, timeouts and usage data ourselves.
- Proposed: start with one adapter for the OpenAI-compatible chat format, which many
  providers offer. Add another only when a provider we have chosen needs it.

## D6: Retry and fallback

**Decision.** Benchmark runs retry with a fixed model. Normal mode may fall back to
another model or provider.

**Rationale.** A benchmark result is only meaningful if one model produced it.

**Consequences.**

- A benchmark run fails if its model stays unavailable until the deadline.
- Proposed: the model is fixed whenever it is given on the command line. Fallback must
  be enabled explicitly, and each step records the model that was used.

## D7: Configuration and API keys

**Decision.** Keys come from environment variables or a local `.env` file. The model and
provider come from configuration or the command line. Each provider supports several
keys, with rotation. Secrets are never command-line arguments.

**Correction.** The first agreement made several keys optional. The project requirements
make them mandatory, together with rotation.

**Rationale.** Command-line arguments are visible in process lists and shell history.
Rotation keeps a run alive when one key reaches its limit.

**Consequences.**

- The client tracks the state of each key and never logs its value.
- Rotation works in every mode, because changing the key does not change the model.

## D8: Agent loop

**Decision.** One shared agent loop. Everything specific to a benchmark lives in a
strategy.

**Rationale.** Both benchmarks need the same iterations, budget, metrics and recovery.
One loop means one place to fix, test and explain them.

**Consequences.**

- The loop never checks which benchmark is running.
- If a benchmark needs something new, extend its strategy first. Change the loop only if
  both benchmarks benefit.

## D9: Test isolation

**Decision.** Development feedback is separate from the final evaluation. Held-out tests
are never accessible to the agent.

**Rationale.** A result is only honest if the agent could not see or adapt to the tests
that judge it.

**Consequences.**

- The agent may use every test supplied in its task input.
- Final evaluation is a separate command that runs after the agent has stopped. Its
  results never return to the agent.
- Held-out tests never appear in prompts, containers, MCP servers or agent logs.
- Candidate solutions are untrusted. The MBPP test tool runs them through the same
  isolated runtime as the sandbox, not inside the MCP server process.

## Open points

None of these blocks the first steps of the
[implementation order](../README.md#implementation-order).

| # | Question | Working default | Decide before |
|---|---|---|---|
| 1 | Do both developers acknowledge the D4 and D7 corrections? | As corrected | Application code starts |
| 2 | Who takes stream A and who takes stream B? | Unassigned | Application code starts |
| 3 | Are checkpoint recovery and the limit of three tries per iteration confirmed (D2)? | As proposed, with a configurable limit | Recovery is implemented |
| 4 | Does a retry run the same code again or ask the model for new code (D2)? | The same code | Recovery is implemented |
| 5 | Is the local runtime acceptable as an explicit option (D3)? | Yes | The sandbox command line is finished |
| 6 | Should generated code that raises `SystemExit` end the task? | Yes, recorded as a failure | The loop is finished |
| 7 | Do the SWE-bench test scripts work without network (D3)? | Assume yes; check on the first tasks | The SWE-bench tools are finished |
| 8 | Which free providers and models do we use? | One provider for the first milestone | Benchmarking starts |
| 9 | What exact output will external sandbox checks expect? | Unknown: plain output and the exception's last line | The sandbox command line is finished |
