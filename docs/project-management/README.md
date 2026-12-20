# Engineering workflow

How we plan tasks, handle changes and bugs, record decisions and hand work over between
sessions. It applies to both developers and to any AI tool, whichever provider it uses.

[CONTRIBUTING.md](../../CONTRIBUTING.md) stays the authority for Git, approvals, review,
merging and quality checks. This guide links to it instead of repeating it. Jira holds
the plan and the task state; Git and GitHub hold the code and the evidence.

## Task numbering

Every planned item has a hierarchical number with two-digit levels, written at the start
of its Jira summary:

| Level | Example | Jira issue | Git |
|---|---|---|---|
| 1 | `04` | Epic: one phase of the plan | None |
| 2 | `04.02` | Task: one branch and one Pull Request | Its own branch |
| 3 | `04.02.01` | Subtask, when a task needs one | Commits on its task's branch |

- Jira issue keys (`AGENT-<number>`) remain the technical identifiers, used in commit
  messages and Pull Requests. The hierarchical number only orders and groups the plan.
  Neither appears in branch names, Pull Request titles or commit subjects
  ([CONTRIBUTING.md section 3](../../CONTRIBUTING.md#3-branches-and-commits)).
- Existing numbers are never renumbered or reused. New work gets the next free number
  at its level; dropped work keeps its number and is closed in Jira.
- A subtask that grows into separate review work becomes a task with its own issue and
  branch.

## Decomposition, dependencies and parallel work

- Split work until each task is one logical change that one review can cover, within
  the commit size limits of
  [CONTRIBUTING.md](../../CONTRIBUTING.md#commit-size-and-atomicity).
- Give each task acceptance criteria that can be checked, in our own words. They become
  the checkboxes of the Pull Request.
- Record each dependency as a Jira link from the dependent issue (*is blocked by*), and
  in the Handoff section of the Pull Request while it is open.
- A task starts only when every prerequisite is merged into `main`. Work that depends
  on an unmerged task waits: never guess its implementation or anticipate its
  interface. Independent parts of the same task can go ahead.
- Parallel work follows the two streams of the
  [implementation order](../architecture/README.md#implementation-order). The streams
  meet only through the [shared interfaces](../architecture/interfaces.md) and the fakes
  built in step 0, so neither waits for the other's internals.
- A change to a shared interface is discussed by both developers before it is
  implemented, and gets its own task.

## Requirements and change requests

The project subject is the source of requirements. It stays local
([CONTRIBUTING.md section 2](../../CONTRIBUTING.md#2-confidentiality)); Jira issues and
documents describe requirements in our own words.

A change request is anything that changes agreed acceptance criteria, an agreed
specification, a shared interface or an architecture decision, whoever notices it:

1. Stop the affected work and describe the change in a Jira comment on the issue: what
   changes, why, and what it affects.
2. Both developers agree on it, or reject it, in Jira or in the Pull Request.
3. Record the outcome where it belongs: the Jira acceptance criteria, an
   [architecture decision](#architecture-decisions) or the shared interfaces.
4. Implement it in the current task only if it stays within that task's scope.
   Otherwise create a new issue and branch.

Ambiguous requirements are questions, not change requests: ask before implementing.
Unrelated problems found during a task get their own issue, unless the developer who
approved the task explicitly extends its scope. The Pull Request then names the
extension under *Changes*.

## Bug lifecycle

A bug is any behaviour that differs from what was agreed, including failures of the
development infrastructure. Record it in its own Jira issue, or in the issue whose
approved scope includes the fix. A bug found and fixed in the open Pull Request that
introduced it needs no record. Record each stage as it happens:

| Stage | Record |
|---|---|
| Discovery | Where and when it appeared, with a link: CI run, test, command output |
| Reproduction | Minimal steps that trigger it, or why it cannot be reproduced |
| Impact | What fails, for whom, and whether `main` or other work is affected |
| Root cause | The mechanism, confirmed with evidence, not the symptom |
| Decision | The chosen fix, the alternatives considered and why they were rejected |
| Fix | The task and Pull Request that contain it |
| Affected files | The files the fix changes |
| Regression test | The test that would have caught it, or why none is possible and what verifies the fix instead |
| Verified resolution | Evidence that the fix works where the bug appeared, after the merge |

The issue is closed only after verified resolution. A fix that passes locally but needs
CI, GitHub or Docker to prove it stays open until that evidence exists.

### Example: CI failure after a merge

| Stage | Record |
|---|---|
| Discovery | [CI run 50285844204](https://github.com/MariiaLagutina/Agent-2.0/actions/runs/50285844204) failed on 18 December 2026, shortly after [Pull Request #10](https://github.com/MariiaLagutina/Agent-2.0/pull/10) was merged. |
| Reproduction | Edit the description of a merged Pull Request whose branch was deleted. The `edited` event starts CI. |
| Impact | The `naming` and `confidentiality` jobs fail on a Pull Request that is already merged. `main` and its own CI run are unaffected, but a red run can hide or be mistaken for a real failure. |
| Root cause | The workflow listens to `edited` to re-check titles and descriptions. GitHub also sends it for closed and merged Pull Requests. The commit checks then use a range up to the Pull Request's head commit, which no longer exists after the branch is deleted: `Invalid revision range`. |
| Decision | Skip every CI job for Pull Requests that are not open. Dropping `edited` was rejected because description edits on open Pull Requests must still be checked. A closed Pull Request needs no checks, and `main` is checked by its own push run. |
| Fix | Prepared in AGENT-17 as an explicit scope extension, flagged for review. Not yet published. |
| Affected files | `.github/workflows/ci.yml` |
| Regression test | None automated: workflow triggers cannot run locally. Verification on GitHub instead: the checks still run for an open Pull Request, and editing a merged Pull Request's description skips them. |
| Verified resolution | **Pending** until that GitHub verification succeeds. |

## Architecture decisions

Architecture decisions live in
[docs/architecture/adr/decisions.md](../architecture/adr/decisions.md), and nowhere
else.

- A decision about components, shared interfaces, dependencies or external behaviour
  gets a record there. Process and infrastructure choices are recorded in the Pull
  Request under *Changes*, and in Jira when they fix a bug.
- A new record takes the next number (`D10`, `D11`, ...) and follows the existing
  structure: decision, rationale, consequences, and a status in the index table.
- Agreed records keep their history. To change one, both developers agree first; the
  change then either corrects the record and says so in its status, as D4 and D7 do,
  or adds a new record and marks the old one `Superseded by D<number>`.
- Unresolved questions go to the *Open points* table with a working default and the
  moment by which they must be decided.

## Session handoffs

A session ends when a developer or an AI tool stops working on a task. Whoever continues
needs the state, not the conversation that produced it.

| Where | When |
|---|---|
| The *Handoff* section of the Pull Request description | The task has an open Pull Request |
| A Jira comment on the task's issue | There is no Pull Request yet, or the task is blocked |

A handoff is a few lines: the state, the next concrete step, unmerged prerequisites,
open decisions and, where relevant, changed interfaces and the downstream tasks they
affect. Refer to the *Changes* and *Verification* sections of the Pull Request
instead of repeating them. Update the same section or add a new comment when the state
changes; do not keep a running log.

After a merge, write the handoff as a Pull Request comment instead of editing the merged
description. Editing it currently makes CI fail, as in the
[example above](#example-ci-failure-after-a-merge), until that fix is merged and
verified.

A handoff never contains raw conversation logs or prompts, personal or tool-specific
configuration, credentials, or subject or grader content. Private notes of a tool or a
developer can help their own sessions but never replace the shared handoff.

## Session procedures

### Session start

1. Show the working tree status and run `git fetch --prune origin`. If there are
   uncommitted changes you do not own, stop and ask their owner.
2. Read the Jira issue and the latest handoff in the Pull Request or Jira. If Jira is
   unavailable, use the accessible Pull Request information and the task context the
   developer supplies, and name the missing information explicitly instead of
   inventing it.
3. Check that every prerequisite issue is merged into `main`. If one is missing, stop
   the dependent work and report it in the handoff.
4. For a new task, follow the Start steps of
   [CONTRIBUTING.md section 5](../../CONTRIBUTING.md#start). For an existing branch, merge
   `origin/main` into it when it needs changes from `main`, as described under
   [Work](../../CONTRIBUTING.md#work).
5. After any synchronization that changes the branch, run `scripts/check.sh`.

### Session completion

1. Run `scripts/check.sh` and note what was and was not verified.
2. Commit finished logical changes following the approval checkpoints of
   [CONTRIBUTING.md section 4](../../CONTRIBUTING.md#4-approval-checkpoints). Mention any
   uncommitted work in the handoff.
3. Update the handoff and the Jira status.
4. Check `git status --short --branch` and report it only if it is not clean.
