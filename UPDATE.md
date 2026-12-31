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
- Agents load skills with the `skill` tool, only the ones their prompt names (`kit/agents/*.md`, the "Load skills" line). A skill no prompt names is loaded only when `lead` is told to load it.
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

1. The "Load skills" line of every agent that should use it (`kit/agents/*.md`), with any condition ("when the contract touches `.ts` files").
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

### 2026-12-29: issue tracking

Source: mattpocock/skills `4cf254e` (pin unchanged). pstack `6bece8d` had nothing suitable.

- **Adapted:** `issue-tracking` takes its `gh` conventions from `setup-matt-pocock-skills/issue-tracker-github.md` and its issue layout from `to-tickets`. The lifecycle, actor labels, posting script and privacy check are new, because no upstream skill follows a task from plan to done.
- **Wired:** `lead`, `coordinator`, `fleet-setup` and the `project-tools` template (off by default). `kit/opencode.jsonc` denies direct `gh` writes so that posts pass the privacy check.
- **Skipped:** `implement-spec` (replaces `coordinator`), `to-spec` (the plan file does this), `triage` (sorts incoming requests), `wayfinder` (tracks planning decisions only).
- **Open:** test the script against real GitHub, and the `gh` rules with chained commands in OpenCode. Vendor logos on comments were considered and left out.

### 2026-12-22: project learning

Fleet originals inspired by the Harness² methodology (no upstream code or commit imported; vendor pins unchanged). Added `harness-recall`, `harness-refinement`, `harness-evaluation` and `harness-reflection`. Integrated bounded strategy comparison and project-local evidence into the existing workflow. Skipped the upstream executor and plugin to keep routing and approval with the fleet.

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
- **Open:** `create-formal-verification-skill` still points to `/statechart` and `/maintain-formal-verification-skill`, which the kit does not have. Its TLA+ path needs an adaptation or a bridge.

### Earlier migrations

The first mattpocock/skills picks and the first 18 pstack principles predate this log. Their selection reasons were not recorded.
