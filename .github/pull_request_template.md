<!--
Title: descriptive, without a Jira issue number.
Replace every comment. Leave a box unchecked until there is evidence for it.
Do not paste the original project subject, grader content or credentials.
-->

## Task

- Jira: <!-- [AGENT-<number>](https://mlsp.atlassian.net/browse/AGENT-<number>) -->
- Squash subject: <!-- `<imperative summary>`, without a Jira issue number -->
- Squash body: <!-- `Jira: AGENT-<number>` -->
- Goal: <!-- The expected outcome, in your own words -->

## Acceptance criteria

<!-- One checkbox for each criterion of this Jira issue, in your own words. -->

- [ ] <!-- Criterion, and how it was verified -->

## Implementation

<!-- What changed and why, one checkbox per item. -->

- [ ] <!-- Item -->

## Technical decisions

<!-- Choices made, alternatives rejected, interface changes. Write "None" if not applicable. -->

-

## Verification

<!-- Exact commands and actual results for the latest commit. State what was not run. -->

- [ ] `scripts/check.sh`: <!-- result -->

How the reviewer can verify this independently:

1.

## Documentation

<!-- Documents that need an update. Write "Not applicable" and the reason if there are none. -->

- [ ] <!-- Document -->

## Review focus

<!-- Files or behaviour that need the closest attention, and why. -->

-

## Limitations

<!-- Known gaps, risks and follow-up issues. Write "None" if not applicable. -->

-

## Handoff

<!--
Where the next session, of any developer or tool, picks up. Update it when the state
changes; after the merge, add a comment instead. Refer to Implementation and
Verification instead of repeating them. No conversation logs.
See docs/project-management/README.md.
-->

- State: <!-- Done, in progress or blocked; what remains -->
- Next step: <!-- The first concrete action -->
- Depends on: <!-- Unmerged prerequisite issues, or "None" -->
- Affects: <!-- Changed interfaces and downstream tasks, or "None" -->
- Open decisions: <!-- Questions waiting for a developer, or "None" -->

## AI usage

<!-- Tools used, for which parts, and how you checked the output. Write "None" if not applicable. -->

-

## Review and merge readiness

<!-- A human confirms the review items. An AI tool checks them only when told to. -->

- [ ] One logical task, linked to one Jira issue
- [ ] No subject text, grader content, credentials or personal AI configuration
- [ ] The author reviewed the full diff and can explain every change
- [ ] The other developer approved the latest commit
- [ ] All CI checks pass on the latest commit, including the planned squash commit message
- [ ] Every acceptance criterion that can be verified before the merge is met

## After the merge

- [ ] The actual squash commit on `main` has the planned subject and body

<!--
AI review does not count as approval. New commits require renewed approval
(see CONTRIBUTING.md).
-->
