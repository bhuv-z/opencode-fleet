# Issue and comment templates

A draft is the human text only. The script adds the whole persona frame: the agent's picture, the heading, the `re:` and `posted by` line, the `<br clear="all">` and rule, the model and unit footer, and the hidden markers. Never write any of them, never copy a frame from another post, and never pass a parent or a side. A draft that supplies a protocol marker is refused. Leave out empty sections. The Privacy rules in `SKILL.md` apply to every word: no personal data, and only project-relative paths. Redaction beats fidelity.

Drafts live in `.opencode/plan/<task>.issue/`: `title.txt` for the title and `<event>.md` for each body or comment. The title is one line of plain text.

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

Start with whichever sections are known and add the rest with `update`, each under a new event name. Mark an undecided plan `## Steps (draft)`. Step IDs match the plan. `tick` finds a step by its bold ID at the start of a checklist line, and only on an issue this script opened. Never tick by editing the body. Leave the checkboxes unchecked in the draft: the script owns the ticks and keeps them across `update`.

A user-only live check, such as A5.4, stays unchecked in the draft and in every post until the user says it passed.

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

## Security finding placeholder

Never describe an unfixed security problem, even vaguely, and never describe a finding whose explanation needs private paths, source or data. Post only the sanitized status below and keep the evidence in the local plan and review files. `lead` tells the user directly. Any other agent, including `coordinator`, reports it only to `lead`, privately. Use this text in the post:

```markdown
A finding is being handled privately. Details are not recorded here.
```

## Final comment

```markdown
**Delivered:** what changed for the user.
**Checks:** command, exit code, counts.
**Differs from the plan:** each deviation and its reason, or "nothing".
**Left open:** follow-ups, or "nothing".
```

## What the reader sees

The script wraps a right-side draft like this (invented repository and comment number). The draft is only the middle line.

```markdown
<img src="https://github.com/acme/widgets/raw/HEAD/.opencode/skills/issue-tracking/assets/builder.png" alt="builder" width="140" align="right">

### ↩️ BUILDER · `step-S2`
<sub>re: <a href="#issuecomment-1234">breakdown</a> · posted by <b>coordinator</b></sub>

**Done:** retry on failure now works.

<br clear="all">

---
<sub>🔩 <i><b>Model:</b> provider/model</i> · <b>unit</b> <code>builder</code></sub>
```

If the parent was never posted, the line reads `re: breakdown` without a link. If the post is refused because a denylist term sits in the generated header or footer, stop and tell the user. Do not rework the draft to avoid it.
