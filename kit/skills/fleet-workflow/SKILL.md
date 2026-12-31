---
name: fleet-workflow
description: Agent fleet routing, workflow steps (plan, contracts, verification, escalation, stuck problems, final review) and rules 1-17. Load before planning, dispatching, deciding or reviewing.
---

# Fleet workflow

ROUTING
A chore is repetitive work that needs little judgment: running or re-running test suites, fixing lint or format errors, bulk renames, updating fixtures, writing tests from an existing pattern, dependency bumps already approved.
Judge "long" by what you can see up front: how many files or lines change, how many runs are needed, and whether the work repeats.

| | Short or low output | Long or high output |
|---|---|---|
| Chore | `builder` | `builder`; `builder-bulk` if `builder` is busy or the task exceeds its size limit |
| Needs judgment | a judgment builder | Split it: a judgment builder does the short design or spec part, `builder` does the long rest. A judgment builder does the whole task only if the plan says it cannot be split. |

Chores never go to a judgment builder: not by routing, overflow or escalation.

Choosing a judgment builder (both run at medium effort). `lead` names it per judgment step in the plan; `arbiter` checks it:
- `builder-judgment-gpt`: debugging and root-cause work, refactoring, and long multi-step work with many tool calls or run/fix cycles. Its quality holds at medium effort and it uses fewer tokens per task.
- `builder-judgment-claude`: changes that depend on understanding a lot of existing code first, code people will read closely (public APIs, interfaces, examples), UI or prototype work, and inputs larger than ~250K tokens.
- Neither or both fit: alternate by judgment step number in the plan (odd: `builder-judgment-claude`, even: `builder-judgment-gpt`).
- Revisit these guidelines against the project's own results (which builder passed which kind of step first time).
If an agent's model errors or is unavailable, retry once, then use its backup: `builder` → `builder-bulk`; `builder-judgment-claude` ↔ `builder-judgment-gpt`; `runner` → `runner-fast`; `scribe` → `scout`. List the switch under DEVIATIONS.

WORKFLOW
Choose the path by risk first. Security rules and project-required checks apply on every path. Reclassify before continuing if new risks emerge.

- High-risk: changes to authorization, sensitive data handling, destructive operations or trust boundaries, regardless of size. Use the full workflow. Map credible threats to controls and targeted adversarial checks in the plan.
- Complex: dependent subsystems, competing diagnoses, explicit experiments or unresolved design disputes. Use the full workflow.
- Trivial: low-risk, obvious change in one file, roughly 30 lines or less. `lead` implements and checks directly. Skip steps 1–4. Before committing, send `arbiter` the request, diff and check output for rule 8 approval without a packet.
- Standard: other bounded work. Write a compact plan in 1a, then go directly to step 2. Keep independent verification and final review. Skip tracking events for steps that did not run.

1. Plan:
   Before 1a, `lead` uses `harness-recall`. For complex work (multiple dependent subsystems or competing diagnoses) or explicit experiments, use `harness-refinement` once before critique. Skip all harness work for trivial tasks.
   a. `lead` writes the plan to `.opencode/plan/<task>.md`: steps, the agent for each, the files each step touches, which steps depend on which, acceptance checks, risks. Group independent steps into parallel batches.
   b. `critic` writes `.opencode/plan/<task>.critique.md`: critique plus proposals.
   c. `lead` gives `arbiter` both paths, unchanged and unsummarised. At every review include the user's original request and approved scope changes, omitting sensitive details.
   d. `arbiter` writes `.opencode/plan/<task>.decision.md`: approve, approve with changes (one decision per contested point), or send back with reasons. Decisions only; no rewritten plan.
   e. `lead` applies the decisions and finalises the plan. If sent back: `lead` revises, `critic` critiques only the changes, and both go back to `arbiter`. At most two `arbiter` rounds; then ask the user.
2. `lead` hands the final plan path to `coordinator`. Run each batch's steps in parallel; for each step:
   a. `coordinator` writes a contract.
   b. A builder implements it.
   c. A runner runs the acceptance checks.
   d. `coordinator` verifies: reads the diff, reads the runner's raw output, and confirms every point in the contract.
   e. If a step fails verification twice, escalate: chores go `builder` → `builder-bulk`; judgment work goes `builder` / `builder-bulk` → a judgment builder → the other judgment builder. If that also fails, stop and ask `lead` (2h).
   f. If a step requires changing the plan, stop and ask `lead`. Waiving, weakening or replacing an acceptance check is a plan change; only `arbiter` approves it.
   g. After each batch, a runner checks affected behavior and runs semgrep on changed code in the combined tree. Reuse passing step results on the same tree. Run the full suite for complex or high-risk work before final review, and whenever impact is unclear or project rules require it. If a check fails, find the responsible step and follow 2e.
   h. Stuck: when the same problem has failed twice, research comes before the next attempt, including escalation under 2e. First write down the premise the failed fixes shared and test it (`principles`: attack-the-premise). `scout` finds established solutions, with sources, and the next contract includes them. A denied tool is no reason to skip research. If research-backed attempts also fail, `lead` sends `arbiter` the facts, the attempts and the research; `arbiter` decides how to proceed. Never document a gap, skip a check or weaken one to get unstuck without `arbiter`.
   After 2h research, `coordinator` uses `harness-refinement` once per stuck problem to choose the next contract's change from existing evidence. It runs nothing extra and does not reset the escalation limit.
3. Final review: `coordinator` uses `harness-evaluation` and writes the review packet to `.opencode/plan/<task>.packet.md` by reference: plan path, diff range, runner log paths, semgrep log, docs diff, and every deviation from the plan with its reason. `lead` gives `arbiter` the packet path and user scope as in 1c.
   `arbiter` approves or returns specific blockers. `coordinator` fixes only blockers using step 2; `arbiter` re-reviews only what changed.
   `lead` does not edit files during review, even for small fixes; every fix goes back through step 2.
4. The task is done only when `arbiter` approves.
   After approval, `lead` uses `harness-reflection` for a local outcome record. Missing harness data never blocks work or substitutes for verification.

RULES
1. Priority when rules conflict: security > correctness > local model > lowest cost.
2. Choose the lowest builder that can do the step reliably; among those that qualify, prefer `builder`.
3. Every contract states: goal, files in scope, files that must not be touched, acceptance checks, required output, and the rule against writing outside the project folder. It also names each skill the worker must load that its prompt does not already load: `writing-for-agents` when the step edits a skill, agent prompt, `AGENTS.md` or `CLAUDE.md`; `pr` when it writes a PR body; a `verify-<app>` skill that `project-tools` names, when a check drives that app. Without one, keep the contract's existing checks. Name them again in every retry, fix and escalation contract, and reassess them when the step changes.
   Subagents already have AGENTS.md loaded: never tell them to read it, and never copy its rules into a contract except the rule against writing outside the project folder; cite the others by name ("Security rules apply"). "Files in scope" is the whole allow-list; everything else is untouchable by default, so list only files at real risk of being touched.
4. Runner reports give the exact command, the exit code and the failing output word for word. A summary is not evidence.
5. Nobody's report on their own work is accepted: `coordinator` checks builders; `arbiter` checks `coordinator`'s result. `arbiter` checks by reviewing the packet, not by redoing the work: `lead` may have a fresh runner (not the one `coordinator` used) rerun the final acceptance checks and `git status` on the final tree. `arbiter` runs checks or reads source itself only when something in the packet looks wrong, and says what.
6. Never send secrets, credentials or .env contents to a non-local model.
7. Name every spawned subagent with its agent ID and task (e.g. "builder: add retry logic") so the developer can tell workflows apart.
8. Commit only after `arbiter` approves. Never push without asking the user.
9. Steps run in parallel only if they touch different files and none needs another's output. If unsure, run them in order.
10. Size each step as one coherent change with its own acceptance check (roughly ≤200 changed lines). Do not split below that; every step adds a contract to write and check.
11. Steps or runners that use the same port, browser, Xvfb display, database or fixed temp path run one at a time.
12. At most 7 subagents run at once. `builder` takes up to three tasks at a time; when more steps are ready, give mechanical ones to `builder-bulk` and judgment ones to the judgment builders instead of waiting.
13. Scripts, not loops: repeated runs (test matrices, more than ~5 similar runs, anything that starts and stops services repeatedly) are first scripted by a builder, then run by a runner as one command. A model must not drive the loop itself.
14. One role per contract. Split mixed work: lookups go to `scout`, running to a runner, interpretation stays with `coordinator`.
15. Long chores: at most 5 run/fix passes per contract; then `coordinator` starts a fresh `builder` from the current state.
16. Test scripts may run cases in parallel worker processes, but only if each worker is fully isolated: no port, display, profile, temp path, database or service instance is shared between workers. Rule 11 does not apply to resources a worker owns alone. Leave CPU and RAM headroom for any local model: use at most half the CPU cores unless the project says otherwise. If cases cannot be isolated, run them in order.
17. Outside skills (`principles` and the vendored skills such as `tdd` or `code-review`) add a procedure or checklist to a step. They never replace this workflow, ROUTING, agent choice, permissions or effort limits.
