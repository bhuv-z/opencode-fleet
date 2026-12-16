---
name: Engineering principles
description: Engineering principles, one short reference file each, picked from pstack. Load to see which principles apply to your role, then read only those files from reference/.
---

# Engineering principles

Each principle is a short file in `reference/`. Read the ones listed for your role when the work matches their trigger; skip the rest. They add discipline to a step. They never replace the fleet's workflow, routing, permissions or effort limits.

## Builders (all four)

- `test-behavior-not-implementation.md`: whenever you write, change or keep a test.
- `fix-root-causes.md`: whenever you debug.
- `boundary-discipline.md`: validation, error handling, adapters.
- `type-system-discipline.md`: designing types or signatures.
- `make-operations-idempotent.md`: commands, pipelines, jobs or anything that may rerun after a crash.
- `prove-it-works.md`: before you report done.
- `blast-radius.md` (judgment builders): a change whose effects reach beyond the diff.

## Runners

- `prove-it-works.md`: check the real artifact, never a proxy.

## Planning and coordination (`lead`, `critic`, `coordinator`)

- `attack-the-premise.md`: two fixes sharing one premise failed the same check (step 2h).
- `separate-before-serializing-shared-state.md`: parallel steps or workers that might write the same file, key or branch.
- `build-the-lever.md`: non-trivial edits, migrations or checks; script the work instead of doing it by hand.
- `sequence-verifiable-units.md`: ordering steps and batches.
- `encode-lessons-in-structure.md` (`lead`): a lesson that keeps coming back belongs in a permission, check or lint, not more text.

These apply when planning, never inside a builder's contract. The plan names the step that does the work:

- `subtract-before-you-add.md`: remove dead code or redundant layers first, as its own step.
- `migrate-callers-then-delete-legacy-apis.md`: only where no external users depend on the old interface.
- `redesign-from-first-principles.md`: fit a new requirement into the design instead of bolting it on.
- `outcome-oriented-execution.md`: a migration phase may break named checks only if the plan declares it and `arbiter` approves (step 2f).
- `never-block-on-the-human.md`: settle reversible execution choices inside the fleet and record them under DEVIATIONS. Ambiguous requirements, irreversible actions and the Security rules still go to the user.

## Review (`arbiter`)

- `prove-it-works.md` and `test-behavior-not-implementation.md`: judge the evidence and the tests in the packet.

## Docs (`scribe`)

- `unslop.md`: before handing back any prose.

Source: [backnotprop/pstack](https://github.com/backnotprop/pstack), MIT licence in `LICENSE-pstack`. Files are unmodified except for a removed frontmatter flag.
