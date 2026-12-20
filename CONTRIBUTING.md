# Contributing

Mandatory workflow for both developers and any AI tool they use. The rules are
the same whichever tool you choose, and they apply whether or not GitHub
enforces them. The Jira project key is `AGENT`.

## Project stage

**Current stage: Collaborative Development.** Every Pull Request needs the other
developer's approval before it is merged, whoever wrote it (section 6). Protection of
`main` enforces this, including for the repository owner.

Migration Bootstrap has ended, and its exception to peer approval ended with it.

## 1. Principles

- The two developers are equal peers. Neither merges their own work
  without the other's approval.
- Each developer is responsible for everything they submit, including
  AI-generated code, and must be able to explain it.
- AI tools propose; humans decide. "Human approval" below means approval by the
  developer operating the tool. "Peer approval" means approval by the other
  developer.

## 2. Confidentiality

- Never commit the original project subject or the supplied grader, in any
  format, whole or in part. They stay strictly local. Describe requirements in
  your own words.
- The same applies to commits, Pull Requests, Jira issues and CI logs.
- Never commit credentials. Document variable names in `.env.example`, without
  real values.
- Keep personal AI configuration strictly local.
- `.gitignore` is a safety net, not a guarantee: check the staged diff before
  every commit.
- CI must check confidentiality by itself, without relying on local hooks or on
  `.gitignore`, because both can be skipped.
- If something confidential is committed, stop and tell the other developer.
  Revoke exposed credentials immediately. Agree together on any history rewrite.
- Benchmark evidence required for submission is tracked. Check it for secrets
  first. Other evaluation output stays local.

## 3. Branches and commits

One branch per logical task, linked to one Jira issue. Put unrelated changes in
a separate issue and branch.

| Item | Format | Example |
|---|---|---|
| Branch | `<type>/<short-description>` | `feature/sandbox-cli` |
| Commit subject | Imperative summary | `Implement HTTP provider adapter` |
| Commit body | Ends with `Jira: AGENT-<number>` | `Jira: AGENT-30` |
| PR title | Descriptive summary | `Implement HTTP provider adapter` |
| PR description | Contains a `Jira:` line with the issue key or link | `Jira: AGENT-30` |
| Squash commit | Same as commit | Same as commit |

- Branch types: `feature`, `fix`, `refactor`, `test`, `docs`, `chore`.
- Use lowercase words separated by hyphens in branch names.
- Do not put Jira issue numbers in branch names, PR titles or commit subjects.
- End every commit message with the line `Jira: AGENT-<number>`, separated by a blank
  line. The body names no other issue. An explanation before that line is optional.
- Exception: a genuine merge commit, one with more than one parent, needs no `Jira:`
  line. This covers GitHub's **Update branch** button. The checks recognize merges by
  their parents, not their subject, and still scan them for confidentiality.
- All commits, the PR description and the planned squash commit must name the same
  issue. A merge commit that has a `Jira:` line must name it too.
- Keep commit subjects and PR titles within 72 characters, with no final period.

```bash
git commit -m "Implement HTTP provider adapter" -m "Jira: AGENT-30"
```

### Commit size and atomicity

- Each commit must represent one logical, independently understandable change.
- One task branch and one Pull Request may contain multiple logical,
  independently reviewable commits.
- Aim for no more than 300 changed lines per commit. A commit must not exceed
  1,000 changed lines.
- Count both added and deleted lines.
- Split larger changes into meaningful, independently reviewable commits. Do not
  split commits mechanically just to satisfy the line limit.
- The limits apply to commits on the task branch, not to the final squash
  commit. Generated lock files such as `uv.lock` do not count.
- Any other exception requires explicit human approval.

## 4. Approval checkpoints

An AI tool needs explicit human approval at three checkpoints per task:

| Checkpoint | Show first | Approval covers |
|---|---|---|
| **Start** | Task scope, Jira issue, branch name | Creating the branch, local work and commits within the scope |
| **Publish** | Full diff including new files, verification results, commits, PR title and description | Push and PR creation, and later pushes within the same scope |
| **Merge and cleanup** | PR number, head SHA, target branch, approval and CI status, squash message | Squash merge, `main` synchronization and verified branch deletion (section 7) |

- Operations within an approved checkpoint need no further confirmation.
- An approval covers one task and only what was shown.
- Later pushes to an open Pull Request need no new Publish approval while they stay
  within the approved scope: review fixes, merges from `main` and minor corrections.
  A change of scope needs a new approval.
- Worktrees, Pull Request comments, repository settings and any other Git or
  GitHub change need their own approval.

**Stop and report immediately** on unexpected changes, conflicts, failed checks,
confidentiality issues or scope deviations. The approval then no longer applies.

Nobody, human or AI, may:

- commit or push directly to `main`
- force-push to `main`
- push to another developer's task branch without the PR author's agreement
- bypass hooks, CI or repository protection (for example with `--no-verify`)

Never discard, overwrite, stash or reset existing changes without the approval
of the developer who owns them.

## 5. Task workflow

Task numbering, dependencies, change requests, bugs and session handoffs are covered
in the [engineering workflow](docs/project-management/README.md). The Git steps below
take precedence.

Check the working tree before starting a task and before switching branches. Report
it only when it is not clean:

```bash
git status --short --branch
```

### Start

1. Show the status. If there are uncommitted changes, stop and ask their owner.
2. Run `git fetch --prune origin`.
3. Synchronize `main`, fast-forward only:

   ```bash
   git switch main
   git merge --ff-only origin/main
   ```

4. Verify that both commands print the same SHA:

   ```bash
   git rev-parse main
   git rev-parse origin/main
   ```

   If the fast-forward fails or the SHAs differ, stop and investigate. Do not
   reset. The SHA check matters because the fast-forward also succeeds when local
   `main` has commits that were never pushed.
5. After Start approval, create the branch: `git switch -c <branch>`.

Fetching and fast-forwarding a clean `main` need no separate approval.

### Work

- Only the PR author pushes to the task branch by default. Reviewers leave
  findings instead of pushing fixes.
- Stage files by explicit path and review `git diff --cached` before committing.
- Intermediate commits and pushes to a task branch need only the lightweight hook
  checks; CI does not have to pass on every intermediate push. Run the full quality
  checks (section 8) before requesting Publish approval and review.
- To bring in changes from `main`, merge `origin/main` into the task branch, or use
  GitHub's **Update branch** button. Do not rebase or force-push a branch that is
  under review. For a local merge, use the subject `Merge main into task branch` and
  the usual `Jira:` line, which the `commit-msg` hook checks.
- Discuss interface and architecture changes with the other developer before
  implementing them.

### Open a Pull Request

CI requires only a `Jira:` line in the description, with the issue key
(`Jira: AGENT-30`) or its link. The rest of the Pull Request template is a guide
for the reviewer, not a format rule; use what helps the review:

- the acceptance criteria of the Jira issue, one checkbox each, and how each was
  verified
- the verification results, technical decisions and limitations
- the planned squash subject and body, in the template's `- Squash subject:` and
  `- Squash body:` lines; CI checks them like a commit message when they are given
- the handoff ([engineering workflow](docs/project-management/README.md#session-handoffs))

Check a box only when there is evidence for it. An AI tool never checks a human
review or approval item unless that person has explicitly confirmed it.

Keep Pull Requests small enough to review properly, and request a review from the
other developer.

## 6. Peer review

**Every Pull Request needs explicit approval from the other developer before it is
merged.** An AI review can support this decision but never replaces it.

GitHub keeps an approval when new commits are pushed. The author decides whether
a change needs a new review:

| Change after approval | Renewed review |
|---|---|
| Implementation, architecture, interface or security change | **Required**: re-request the review and wait for a new approval |
| Merge from `main` without conflicts, minor correction (typo, wording, formatting, a check fix with no change in behaviour) | Not required; mention it in a PR comment |

When in doubt, re-request the review.

### Implementation mode and review mode

| | Implementation mode | Review mode |
|---|---|---|
| Purpose | Deliver the assigned task | Assess a Pull Request |
| Code changes | Within the task scope | None without approval and coordination with the author |
| Result | Branch and Pull Request | Findings for the human reviewer |

An AI tool works in one mode at a time and states which one. A request to review
is not permission to fix.

### Review procedure

1. **Identify the revision.** Fetch the remote and record the PR number and the
   full head commit SHA. Report both with the findings.

   ```bash
   git fetch --prune origin
   gh pr view <number> --json headRefOid,baseRefName,state,statusCheckRollup
   ```

2. **Protect the working tree.** Never switch branches over the reviewer's work
   in progress. If the code must be checked out, propose an isolated worktree
   outside the repository:

   ```bash
   git fetch origin pull/<number>/head
   git rev-parse FETCH_HEAD   # must equal the SHA from step 1
   git worktree add --detach ../review-pr-<number> <head-sha>
   ```

   If the SHA differs, the PR has changed: return to step 1. Remove the worktree
   after the review, with approval: `git worktree remove <path>`.
3. **Read before running.** Running checks executes the PR's code. First inspect
   changes to dependencies, hooks, scripts and CI.
4. **Inspect** the task requirements, full diff, implementation, architecture,
   security and tests.
5. **Run** the relevant quality checks and tests. Report the commands and actual
   results, including anything not run.
6. **Explain** what changed, where the reviewer should focus, and how to verify
   the change independently.
7. **Classify** each finding, with its file and line:
   - **Blocking:** must be resolved before merge.
   - **Suggestion:** an optional improvement.
   - **Question:** needs an answer from the author. The reviewer decides whether
     it blocks the merge.

An AI tool must never submit an approval; the reviewer does so personally. In
review mode it must never merge. In implementation mode it may run a merge only
after the other developer's approval and a Merge and cleanup
approval.

## 7. Merge and cleanup

### Before merging

Confirm that:

- the other developer has approved the Pull Request, and re-approved after any change
  that needs renewed review (section 6)
- all CI checks have passed on the current head commit
- all conversations are resolved and there are no conflicts
- the squash subject and body to be used follow section 3, and passed the CI naming
  check if they are in the PR description

Then, after Merge and cleanup approval, **squash merge**, the only merge method
allowed. Do not use auto-merge.

By default, GitHub leaves the squash commit body empty, which would lose the Jira
issue. Always set the subject and body approved at the checkpoint:

```bash
gh pr merge <number> --squash --match-head-commit <head-sha> \
  --subject "<imperative summary>" --body "Jira: AGENT-<number>"
```

Before the merge, CI checks only the planned message, if the description has one.
After the merge, CI on `main` checks the actual commit and rejects merge commits;
verify it as described below.

### After merging

A squash merge creates a new commit, so Git does not recognize the original
branch as merged and `git branch -d` normally refuses to delete it. Verify
before deleting:

1. Synchronize `main` and compare SHAs as in section 5, steps 1 to 4.

2. Verify that the actual squash commit has the planned message and that the CI
   naming check passes on `main`. If not, stop and report: never rewrite `main`.

   ```bash
   git log -1 --format=%B <merge-commit-sha>
   ```

3. Read the merge details and the local branch tip:

   ```bash
   gh pr view <number> --json state,baseRefName,headRefOid,mergeCommit
   git rev-parse <branch>
   git merge-base --is-ancestor <merge-commit-sha> origin/main && echo "in main"
   ```

4. Delete the branch only if **all** of these are true:
   - the state is `MERGED` and the base is `main`
   - the local branch tip equals `headRefOid`
   - the merge commit is in `origin/main`
5. Run `git branch -d <branch>`. If Git refuses **and** every check above passed,
   `git branch -D <branch>` is safe.

If the local tip differs, the branch may contain unmerged work. Keep it and
investigate.

GitHub deletes the merged remote branch automatically.

Never reuse a completed branch. Start follow-up work from an updated `main`.

## 8. Quality checks

Python 3.10 and `uv` are required. Run the setup once per clone; it installs the
locked tools and the lightweight Git hooks:

```bash
scripts/setup.sh
```

Run every check locally before requesting Publish approval and review:

```bash
scripts/check.sh               # everything
scripts/check.sh lint format   # only the named checks
```

| Check | Tool |
|---|---|
| `confidentiality` | `scripts/check_confidentiality.py`, on tracked and staged files |
| `lint`, `format` | Ruff |
| `types` | mypy, strict mode |
| `tests` | pytest with coverage |

To fix lint and format findings, run `uv run --locked ruff check --fix .` and
`uv run --locked ruff format .`.

The hooks run only fast confidentiality and naming checks, so the full suite is not
repeated on every commit and push. CI runs the complete suite with the same scripts:

| Where | What runs |
|---|---|
| `pre-commit` hook | Confidentiality of tracked and staged files |
| `commit-msg` hook | Branch name, commit message format, same Jira issue as earlier commits, confidentiality |
| `pre-push` hook | Branch name, confidentiality and naming of each commit to be pushed |
| CI | All checks, each commit, the Pull Request title and Jira reference, and commit messages on `main` (squash commits only) |

- Every CI check must pass on the latest commit before a merge. A failing run on an
  intermediate push does not block further work on the task branch.

- The hooks only check files; they never rewrite them, so benchmark evidence stays
  as it was produced.
- Setting `SKIP` to disable a hook counts as bypassing it (section 4).
- The confidentiality check recognizes file names, credential formats and text
  extracted from a PDF. It cannot recognize a short quotation or a renamed grader
  file, so reviewing the diff is still necessary.
- Add dependencies with `uv add` (`uv add --dev` for tools) and commit `uv.lock`.

Coverage must be reported; there is no minimum for now. State clearly in the Pull
Request what was not verified.

Checks must never need real LLM API keys. Never weaken a test or a check to hide
a failure.
