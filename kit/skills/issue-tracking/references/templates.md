# Issue and comment templates

The script adds the actor line and a hidden marker. Do not write either yourself. Leave out empty sections. The Privacy rules in `SKILL.md` apply to every word: no personal data, and only project-relative paths.

## Issue body

```markdown
## Problem

What is wrong or missing, and who it affects.

## Goal

What will be true when this is done, from the user's point of view.

## Steps

- [ ] **S1** Short outcome (`builder`)
- [ ] **S2** Short outcome (`builder-judgment-gpt`), after S1

## Acceptance checks

- Observable result, and the command that proves it

## Out of scope

- What this task deliberately leaves alone
```

Start with whichever sections are known and add the rest with `update`. Mark an undecided plan `## Steps (draft)`. Step IDs match the plan. `tick` finds a step by its bold ID at the start of a checklist line.

## Breakdown comment

```markdown
| Batch | Step | Agent | Waits for |
|---|---|---|---|
| 1 | S1 Add the retry setting | `builder` | |
| 2 | S2 Handle a failed retry | `builder-judgment-gpt` | S1 |
```

## Step comment

```markdown
**Done:** what now works, in one or two sentences.
**Files:** `src/api/client.ts` (project-relative, only if useful)
**Checked by:** `runner`: `uv run pytest tests/api`, exit 0, 42 passed.
**Differs from the plan:** the deviation and its reason. Leave out if none.
```

## Batch comment

```markdown
Batch 1 passed its gate.

**Gate:** full test suite exit 0, 310 passed. Security scan exit 0.
**Chores:** S4 to S6, renames by `builder-bulk`, checked by `runner`.
**Next:** batch 2 (S2, S3).
```

## Change, escalation or stuck comment

```markdown
**What happened:** one or two sentences.
**Why:** the cause, or "not known yet".
**Now:** what happens next, and which agent does it.
```

## Critique, decision and review comments

```markdown
**Verdict:** approved with changes

- Point raised, and the decision or requested change
```

## Final comment

```markdown
**Delivered:** what changed for the user.
**Checks:** command, exit code, counts.
**Differs from the plan:** each deviation and its reason, or "nothing".
**Left open:** follow-ups, or "nothing".
```
