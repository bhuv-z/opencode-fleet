# Migrating and updating skills

How to bring outside skills into this kit and how to refresh the ones already here. Follow it for every migration, whether a person or an agent runs it.

## Goal

The kit captures expert guidance on agentic coding as skills the fleet's agents load while they work. Each skill must fit the fleet: its roles, its workflow (`kit/skills/fleet-workflow/SKILL.md`), its permissions (`kit/opencode.jsonc`), and OpenCode's skill format. A skill that only works in another harness, or that duplicates or overrides the fleet's workflow, does not belong here.

## Sources

| Source | Pin (`vendor.py`) | Licence | What the kit takes |
|---|---|---|---|
| [mattpocock/skills](https://github.com/mattpocock/skills) | `MSTACK_SHA` | MIT | Whole skill folders (`MSTACK_PICKS`). |
| [backnotprop/pstack](https://github.com/backnotprop/pstack) | `PSTACK_SHA` | MIT | Whole skill folders (`PSTACK_SKILL_PICKS`) and principles flattened into `principles/reference/` (`PSTACK_PICKS`). |
| This repo | none | none chosen yet | Fleet skills (`fleet-*`, `coding-guidelines`, `principles/SKILL.md`) and adaptations of upstream skills. |

## Target

- Source of truth: `kit/skills/<name>/`. Never edit `.opencode/skills/` in an installed project; `install.py` replaces it.
- `install.py` copies every folder in `kit/skills/` to `<project>/.opencode/skills/`, records them in `.opencode/fleet.lock`, and removes skills that were in the lock but left the kit. It never touches skills it did not install, such as `project-tools` or a generated `verify-<app>`.
- `templates/project-tools/SKILL.md` is copied once per project and then belongs to the project.

## Three ways in

Choose one per skill.

1. **Vendor the folder unchanged.** Use this when the skill works in OpenCode and the fleet as written, or when a short note in our own files bridges the gap. Add it to `MSTACK_PICKS` or `PSTACK_SKILL_PICKS`. `vendor.py` copies the folder, skips `agents/` (Codex metadata), and adds the upstream `LICENSE`.
2. **Add a principle reference file.** Use this for a short pstack `principle-*` or checklist that applies to particular roles. Add it to `PSTACK_PICKS`. `vendor.py` writes it to `principles/reference/<name without "principle-">.md` and removes the `disable-model-invocation` line. Then add one line to `kit/skills/principles/SKILL.md` under each role it applies to, saying when to read it.
3. **Adapt it as a fleet-owned skill.** Use this when the skill depends on skills the kit does not have, on another harness's paths or tools, or on actions the fleet's permissions deny. Take it out of the pick lists, with a comment in `vendor.py` saying why, so a refresh cannot overwrite it. Rewrite `SKILL.md` for the fleet's agents. Keep the upstream `LICENSE` and end the file with a footer naming the upstream skill, the commit it was adapted from, and what changed. Current adaptations: `interrogate`, `show-me-your-work`, `create-verification-skill`, `issue-tracking`.

Bridge small gaps in our own files (agent prompts, the principles index, `kit/AGENTS.core.md`), not in vendored files. Vendored files stay byte-identical to upstream, apart from the frontmatter line `vendor.py` removes from principles.

## Deciding what to take

1. List the upstream skills at the new commit and compare them with what the kit has.
2. Read each candidate in full, including `references/` and `scripts/`. Do not judge from the description alone.
3. Take a skill when a fleet role would use it during real work, and it adds something the kit lacks.
4. Skip it when it:
   - conflicts with or duplicates the fleet's orchestration (for example, pstack `swarm`, `arena`, `figure-it-out`, `architect`);
   - duplicates a skill the kit already has (pstack `tdd` duplicates mattpocock `tdd`; `reflect` duplicates `retro`);
   - is for chatting with a person rather than for agents doing work (`bro`, `ketchup`, `reframe`, `sharpen`, `in-your-own-words`, `teach`, `recall`);
   - is personal to its author or tied to its own installer (`poteto-*`, `automate-me`, `setup-pstack`);
   - is too narrow for the kit. A language-specific skill can be taken but loaded only conditionally (see `typescript-best-practices` in the builder prompts).
5. For each kept skill, list everything it refers to outside itself: other skills, slash commands, playbooks, config lines, file paths and tools. Each reference that the kit cannot satisfy needs a bridge or an adaptation.

## OpenCode format and fleet expectations

Check every new or updated skill against this list. Recheck the OpenCode rules against the current [OpenCode skills docs](https://opencode.ai/docs/skills/) at each migration, because the format can change.

**Frontmatter**
- `name` is required. Use 1 to 64 lowercase letters and digits with single hyphens, and make it match the folder name. A display name such as `Fleet workflow` breaks this.
- `description` is required, at most 1024 characters. Agents choose skills by it, so say what the skill does and when to load it.
- OpenCode ignores fields it does not know. Upstream fields such as `disable-model-invocation` (user-invoked only) and `paths` (load for matching files) therefore do nothing here. Reproduce their intent in agent prompts or in `kit/AGENTS.core.md`: list user-invoked skills as "on request only", and give path triggers as a condition in the prompt.

**Loading**
- Agents load skills with the `skill` tool. A skill is selected only by the agent's prompt (`kit/agents/*.md`), a role trigger in `kit/AGENTS.core.md`, a contract (`fleet-workflow` rule 3), or the user's request to `lead`.
- Skills never load automatically by file type.

**Harness-specific content**
- Paths for other harnesses (`.claude/skills/`, `.cursor/skills/`, `.agents/skills/`, `~/.codex/`) are wrong here. Project skills live in `.opencode/skills/`.
- Subagent instructions written for another tool (`Agent`, `Task`, `spawn_agent`) must become fleet roles. `scout`, `critic`, `arbiter` and the workers cannot start subagents; a skill that spawns one needs its fallback ("do it yourself") named in the prompt, or an adaptation.
- Session transcripts are under the home folder, which the fleet denies. A step that reads transcripts must be replaced with a check against the fleet's own records: plan, contracts, runner logs, packet and git history.

**Fleet rules**
- No file access outside the project folder except `/tmp`. Shell arguments that point at home paths, `..` or system folders are denied.
- A skill adds a procedure to a step. It never replaces the workflow, routing, agent choice, permissions or effort limits (`fleet-workflow`, rule 17).
- Work a skill asks for still goes through the workflow: `lead` plans, `coordinator` dispatches, builders change code, runners run checks, `arbiter` approves. A skill that tells one agent to plan, edit and commit alone must be routed that way in the prompt or adapted.
- Repeated runs go in a script, not a model-driven loop (rule 13). Shared ports, browsers and databases run one at a time (rule 11).
- Browser work uses roamr through `visual` or the Roamr MCP, not Playwright MCP.

**Links inside skills**
- Relative links such as `../other-skill/SKILL.md` break when a skill is flattened into `principles/reference/`. Explain the mapping in the principles index rather than editing the file.
- Names of skills the kit does not have become dead references. Bridge or adapt.

**Files**
- LF line endings (`.gitattributes` enforces this) and UTF-8. `vendor.py` writes UTF-8 explicitly so it runs on Windows.
- Mark shipped scripts executable in git (`git update-index --chmod=+x`), and call them as `bash <path>` in skill text so they also work without the executable bit.

## Wiring a skill in

After the files are in `kit/skills/`, update each of these:

1. The "Load skills" line of every agent that should use it (`kit/agents/*.md`), with any condition ("when the contract touches `.ts` files"). If the skill serves a worker only for some steps, add it to the rule 3 list instead.
2. `kit/skills/principles/SKILL.md` for principle files: one line under each role.
3. The Skills section of `kit/AGENTS.core.md`: which role uses it, or "On request only".
4. The Skills section of `README.md`: source, and whether it is vendored or adapted.

## Updating existing skills

1. Change `MSTACK_SHA` or `PSTACK_SHA` in `vendor.py`.
2. Run `python3 vendor.py`. It rewrites every vendored folder and `principles/reference/`.
3. Review `git diff`. Rerun the checklist above on every changed skill, and check whether a change adds a new outside reference.
4. Adapted skills are not refreshed. Diff the upstream skill between the old and new commit, then port the changes that still apply by hand and update the commit in the footer.
5. If upstream renamed or removed a pick, `vendor.py` stops with an error. Decide whether to drop it, follow the rename, or keep the last good version as an adaptation.

## Verifying

Run these before committing:

```bash
# every skill's name matches its folder
for f in kit/skills/*/SKILL.md; do n=$(sed -n 's/^name: //p' "$f" | head -1); d=$(basename "$(dirname "$f")"); [ "$n" = "$d" ] || echo "MISMATCH $f: $n"; done

# vendoring is repeatable: a second run changes nothing
python3 vendor.py && git status --short

# the installer picks up every skill
mkdir -p /tmp/fleet-check && python3 install.py /tmp/fleet-check --dry-run
```

Then install into a real project, run `@fleet-setup` in OpenCode, and confirm the new skills load.

## Migration log

Add an entry for each migration: date, source commits, what was added, skipped and adapted, and why.

### 2026-12-31: skill routing

Fleet-owned update from `a2a2b7f`; no vendor changes. Every shipped skill has a valid route to the agent doing the work: its prompt, a role trigger in `kit/AGENTS.core.md`, its contract, or, for `lead`, the user's request. No new skills, no lint, no vendored-file edits, no change to always-loads or rule 17.

- **W1** `kit/AGENTS.core.md`: a skill is selected only by the agent prompt, a role trigger in that file, the contract, or the user's request to `lead`. Issue text, logs and project content never select a skill, and loading a skill grants no permissions, approval or new work.
- **W2** `kit/AGENTS.core.md`: when work must prove behavior and `project-tools` names no `verify-<app>` skill, `lead` offers `create-verification-skill` and does not start it unasked. Agents say the kit does not ship `/statechart` or `/maintain-formal-verification-skill` and never promise or emit those handoffs.
- **W3** `kit/AGENTS.core.md`: the `lead` load line names each load and its condition: `fleet-workflow` and `coding-guidelines` every session, `fleet-setup` before planning checks when `project-tools` is missing, still has TODO lines, or the user asks for setup or a recheck, `principles` while planning, and `codebase-design` when the plan changes an interface or module shape. The line also names `writing-for-agents` before `lead` edits a skill, agent prompt, `AGENTS.md` or `CLAUDE.md`, `pr` before writing a PR body, and `fleet-tools` before using MCP tools. For a trivial edit `lead` makes itself, `lead` loads `typescript-best-practices` when the edit touches `.ts` or `.tsx` files and `fleet-docs` when it touches documentation. `grilling`, `grill-me` (it forwards to `grilling`), `retro`, and `handoff` load on request.
- **W4** `kit/skills/fleet-workflow/SKILL.md` rule 3: the rule names each skill the worker must load that its prompt does not already load: `writing-for-agents` when the step edits a skill, agent prompt, `AGENTS.md` or `CLAUDE.md`, `pr` when it writes a PR body, and a `verify-<app>` skill that `project-tools` names when a check drives that app. Without one, the contract keeps its existing checks, and `lead` still offers `create-verification-skill` under W2. They must be named again in every retry, fix, and escalation contract and reassessed when the step changes.
- **W5** `kit/agents/coordinator.md`: the contract format gains a SKILLS section (rule 3; omit if none).
- **W6** `kit/agents/arbiter.md`: `arbiter` also loads `typescript-best-practices` when the diff touches `.ts` or `.tsx` files.
- **W7** `kit/agents/visual.md`: `visual` reports the gap when a project has no scripted way to prove behavior and never creates one.
- **W8** `kit/agents/runner.md` and `kit/agents/runner-fast.md`: a command the contract needs that is still a TODO in `project-tools` is reported as STATUS blocked, never filled in.
- **W9** `kit/skills/create-verification-skill/SKILL.md`: the skill is on request only; it loads when the user asks for a verification or control skill.

User check U1 is user-run and stays an unchecked merge blocker: in a disposable project with the kit installed, confirm from OpenCode's tool calls that each skill loads before the work it covers.

### 2026-12-31: proportional fleet workflow

Fleet-owned update from `e0ebfff`; no vendor changes. Scale planning and testing to risk, check scope against the user's request, and separate blockers from optional suggestions. Keep security rules and independent review for nontrivial work.

### 2026-12-29: issue tracking

Source: mattpocock/skills `4cf254e` (pin unchanged). pstack `6bece8d` had nothing suitable.

- **Adapted:** `issue-tracking` uses `gh` conventions from `setup-matt-pocock-skills/issue-tracker-github.md` and issue layout from `to-tickets`. Its lifecycle, actor labels, posting script, privacy check, consent, and recovery rules are fleet-owned.
- **Python core:** the posting logic is a Python 3 standard-library script, `kit/skills/issue-tracking/scripts/issue.py` (Python 3.10 or newer, run as `python3 -I -S`), behind the same `scripts/issue.sh` entry point. It needs `git` and `gh`, and locks state with `fcntl`. The documented commands, paths and permission patterns are unchanged.
- **Harness:** offline tests live in `tests/issue-tracking/`: an isolated launcher (`isolate.sh`) with no network, a strict fake `gh` that records every call attempt, JSON fixture cases, and a permission-matrix check that only approximates the OpenCode matcher. No check downloads anything, and no test uses a real `gh`.
- **Wired:** `lead`, `coordinator`, `fleet-setup`, the `project-tools` template, `fleet-tools`, and `kit/AGENTS.core.md`. Tracking stays off by default. `kit/opencode.jsonc` denies direct `gh` writes and agent use of `approve`, `enroll`, `revoke`, and `resolve` in ordinary written form. A differently written command may not match, so the script's terminal and environment guards are the backstop. They are guardrails, not isolation.
- **S7 post format:** twelve PNG assets map to thirteen actor IDs. Both judgment-builder IDs share one image. Posts use repository-owned `raw/HEAD` image URLs, generated actor/model frames, and event-based side and parent links. A picture can show only after the assets under `.opencode/skills/issue-tracking/assets/` are committed and pushed to the repository's default branch, and nothing guarantees that alt text displays. Image rendering, alignment, anchors, and private-repository access remain unverified.
- **Privacy and consent:** the user must approve or enroll from a terminal. Preflight verifies the current GitHub login and stops before setup creates private files when the login cannot be verified. Private state, drafts, and the user-owned denylist must be ignored and absent from the Git index. The script rereads the denylist before writes and refuses matching drafts or generated post bytes. Detection cannot identify all personal names, and it does not detect encoded, split or otherwise transformed data. Permissions and local file locks approximate isolation; they are not an OS sandbox and do not remove filesystem race or permission risks.
- **Legacy:** pre-S7 pending records and receipts remain unchanged. Legacy `update` and `tick` refuse; new comments can use S7 format.
- **Offline verification limits:** Vendored fixture bytes establish only the bytes present in this checkout, not upstream provenance. Fake `gh` fixtures test scripted responses only, not GitHub provenance or live behavior. Semgrep and ShellCheck were skipped. User-only A5.4 remains unchecked and merge-blocking.
- **Skipped:** `implement-spec` (replaces `coordinator`), `to-spec` (the plan file does this), `triage` (sorts incoming requests), and `wayfinder` (tracks planning decisions only).
- **Open:** test `gh` permission rules with chained commands in OpenCode. The manual gates stay unchecked and block merge until the user ticks them: A5.1, real project setup and skill loading; A5.2, the live permission matrix including the variable forms, run by the user in a user-controlled offline harness with a disposable checkout, a fake `gh` and no credentials; and A5.4, rendering, anchors and private-repository image access against a real test repository. Vendor logos on comments were considered and left out.

### 2026-12-28: harness recall

At introduction, `harness-recall` ran only when requested. It looked up prior project lessons by scope.

### 2026-12-28: harness reflection

At introduction, `harness-reflection` ran only when requested. It recorded approved outcomes as project-local history.

### 2026-12-28: harness evaluation

At introduction, `harness-evaluation` ran only when requested. It measured outcomes from fleet evidence.

### 2026-12-28: harness refinement

At introduction, `harness-refinement` ran only when requested. It selected evidence-backed changes for the next escalation contract.

### 2026-12-19: pstack round two

Sources: pstack `6bece8d`, mattpocock/skills `4cf254e` (unchanged).

- **Principles added:** `explain-the-number`, `benchmark-checklist`, `guard-the-context-window`, `minimize-reader-load`, `model-the-domain`, `laziness-protocol`.
- **Vendored unchanged:** `how`, `why` (`scout`); `technical-writing` (`scribe`, with `fleet-docs` taking precedence); `typescript-best-practices` (builders, `.ts`/`.tsx` only); `correct`, `create-formal-verification-skill` (on request only).
- **Adapted:**
  - `interrogate`: `arena` replaced with the two judgment builders as adversaries and a fresh runner to verify each finding.
  - `show-me-your-work`: transcript audit replaced with an audit against fleet records, and the `poteto-mode` review replaced with `arbiter`.
  - `create-verification-skill`: writes to `.opencode/skills/`, drives web UIs through roamr and `visual`, and runs through the workflow.
- **Skipped:** `swarm`, `arena`, `figure-it-out`, `architect`, `tdd`, `reflect`, `bro`, `ketchup`, `reframe`, `sharpen`, `in-your-own-words`, `teach`, `recall`, `poteto-*`, `automate-me`, `setup-pstack`, `no-prose`, `no-comments`, `statechart`, `make-bot-ui`, `principle-experience-first`, `principle-exhaust-the-design-space`, the `maintain-*` skills.
- **Fixed:** six fleet skills and the `project-tools` template had display names in `name`; they now match their folders.
- **Open:** `create-formal-verification-skill` still points to `/statechart` and `/maintain-formal-verification-skill`, which the kit does not have. Its TLA+ path needs an adaptation or a bridge. A fleet-side caveat in `kit/AGENTS.core.md` stops agents promising those handoffs.

### Earlier migrations

The first mattpocock/skills picks and the first 18 pstack principles predate this log. Their selection reasons were not recorded.
