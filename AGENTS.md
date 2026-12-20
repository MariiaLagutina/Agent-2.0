# Agent Smith — Development Rules

These rules apply to every AI tool used in this repository.
[CONTRIBUTING.md](CONTRIBUTING.md) defines the full workflow and is mandatory:
read it before any Git, Pull Request or review action.

**Current stage: Collaborative Development.** Every Pull Request needs the other
developer's approval before it is merged, including the repository owner's.

## Source of Truth
- Follow the Agent Smith v1.1 subject.
- Never invent requirements or silently change agreed specifications.
- Ask for clarification when requirements are ambiguous.
- The subject and grader are confidential and stay local. Never copy their content into tracked files, commits, Pull Requests or issues; summarize in original wording.

## Development
- Use Python 3.10, uv, and clean software architecture.
- Prefer simple, modular, typed, testable code.
- Implement only the assigned task. Avoid unnecessary abstractions and unrelated changes.
- Preserve existing functionality and agreed interfaces.
- Never modify tests to hide implementation failures.

## Collaboration
- This is a two-developer project.
- Inspect existing changes before editing.
- Never discard, overwrite, stash, or reset existing changes without approval.
- Discuss architectural and interface changes before implementation.

## Git Workflow
- Before a new task: inspect the working tree and stop if it has uncommitted changes. Then run `git fetch --prune origin`, fast-forward `main`, and verify that `main` and `origin/main` have identical SHAs. These steps need no separate approval.
- Check `git status --short --branch` when starting a task and before switching branches; report it only when it is not clean.
- Use one branch per logical task and one Jira issue per branch. Never reuse a completed branch.
- Use descriptive branch names, Pull Request titles and commit subjects without Jira issue numbers. Every commit message, including the squash commit, ends with a separate `Jira: AGENT-<number>` line; only genuine merge commits, such as GitHub's Update branch creates, are exempt (CONTRIBUTING.md section 3).
- The Pull Request description needs a `Jira:` line; the rest of the template is recommended review information. List the Jira acceptance criteria as checkboxes where they help the review. Never check unverified items, or human review without that person's confirmation.
- Obtain explicit human approval at three checkpoints, defined in CONTRIBUTING.md section 4: Start, Publish, and Merge and cleanup. Operations within an approved checkpoint need no further confirmation; any other Git or GitHub change needs its own approval.
- Stop on unexpected changes, conflicts, failed checks, confidentiality issues, or scope deviations. The checkpoint approval then no longer applies.
- Never commit or push directly to `main`.
- Only the PR author pushes to the task branch by default.
- Squash merge only.
- Never bypass hooks, CI, or repository protection.
- After a squash merge, complete the checks in CONTRIBUTING.md section 7 before deleting the local branch.

## Peer Review
- Every Pull Request needs the other human developer's explicit approval. AI review is never approval.
- Substantive changes after approval (implementation, architecture, interfaces, security) require renewed approval; routine merges from `main` and minor corrections do not (CONTRIBUTING.md section 6).
- State whether you are in implementation mode or review mode. Follow CONTRIBUTING.md section 6 when reviewing.
- In review mode, report the exact revision reviewed, preserve the reviewer's working tree, and classify findings as Blocking, Suggestion, or Question.
- Never modify reviewed code without approval and coordination with the author.
- Never submit a Pull Request approval for a human. Never merge in review mode; otherwise merge only after the other developer's approval and a Merge and cleanup approval.

## Planning and Handoffs
- Follow [docs/project-management/README.md](docs/project-management/README.md) for task numbering, dependencies, change requests, bugs and decision records.
- At session start, read the Jira issue and its latest handoff, and check that prerequisite tasks are merged into `main`. Stop work that depends on an unmerged task; never anticipate its interface.
- At session end, update the handoff in the Pull Request's Handoff section, or in a Jira comment when there is no Pull Request. Never include raw conversation logs, personal configuration or confidential content.

## Verification
- Run `scripts/check.sh` after implementation (CONTRIBUTING.md section 8).
- Never claim success without verification.
- Report changed files, verification results, limitations, and unresolved issues.
- Stop for human review.

## Security
- Never expose or commit secrets, credentials, or personal AI configurations.
- Treat generated code as untrusted.

## Communication
- Be concise, precise, and evidence-based.
- Avoid unnecessary explanations and duplicated information.
- State uncertainty instead of guessing.
