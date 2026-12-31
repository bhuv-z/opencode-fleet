# opencode-fleet

A multi-agent setup for [OpenCode](https://opencode.ai) v2 that you install into each project: thirteen role agents (lead, arbiter, critic, coordinator, builders, runners, docs writers), the skills they work from, a shared MCP toolset, and permissions that keep every agent inside the project folder.

```bash
git clone https://github.com/bhuv-z/opencode-fleet.git
python3 opencode-fleet/install.py /path/to/project      # add --dry-run to preview
opencode reload
# then, in OpenCode inside the project:  @fleet-setup
```

`fleet-setup` reads the project, fills in its check commands and project rules, and verifies the agents, skills and MCP servers.

## Requirements

Linux or WSL2, Python 3 (installer and lesson lookup), and OpenCode v2 with these model providers configured: `claude-agent`, `openai` and `lmstudio` (a local Qwen model). The agent files name the models; edit `kit/agents/*.md` to use others.

MCP servers and what they need:

| Server | Needs | Install |
|---|---|---|
| serena, semgrep | `uv` / `uvx` | `curl -LsSf https://astral.sh/uv/install.sh \| sh` (review the script first) |
| shadcn | Node.js (`npx`) | from [nodejs.org](https://nodejs.org) or your package manager |
| codebase-memory | `codebase-memory-mcp` on PATH | see its project's release page |
| sqz | `sqz-mcp` on PATH | see its project's release page |
| roamr-visible, roamr-headless | `roamr-mcp` on PATH, plus Brave | `uv tool install "git+https://github.com/bhuv-z/roamr-mcp@v0.9.7"` |
| deepwiki, context7, drawio | network (public endpoints, no sign-in) | none |

Programs are called by name, so they must be on the PATH of the OpenCode background service, not only your interactive shell. `~/.local/bin` (where `uv tool install` puts them) is often missing from it.

Optional machine-wide plugin: [caveman](https://github.com/JuliusBrussee/caveman) (terse agent-to-agent messages).

## What goes where

| Owned by the kit (replaced on every install) | Owned by the project (created once, never overwritten) |
|---|---|
| `.opencode/agents/*.md` | `.opencode/skills/project-tools/SKILL.md` |
| `.opencode/skills/` except `project-tools` | `AGENTS.md` outside the `<!-- fleet:begin -->` / `<!-- fleet:end -->` markers |
| `.opencode/opencode.jsonc` (generated) | `.opencode/opencode.project.jsonc` (optional overlay) |
| The marked block in `AGENTS.md`, the marked block in `.gitignore`, `.opencode/fleet.lock` | Everything else |

To change config for one project, such as turning on shadcn, put it in `.opencode/opencode.project.jsonc` and rerun `install.py`. Objects merge and lists append, so overlay permission rules come last and win.

The `.gitignore` block tracks the kit files and ignores plans and caches. Skip it with `--no-gitignore`.

To update a project, pull this repo and rerun `install.py`. Kit files removed from the kit are removed from the project; `fleet.lock` records the kit commit each project runs.

## Skills

- Fleet-owned, inspired by [Harness²](https://github.com/google-research/harness2): `harness-recall`, `harness-refinement`, `harness-evaluation`, `harness-reflection`. No upstream code, plugin or model training required.

- Fleet: `fleet-workflow`, `coding-guidelines`, `fleet-docs`, `fleet-tools`, `fleet-setup`, `principles`.
- Vendored from [mattpocock/skills](https://github.com/mattpocock/skills) (MIT): `tdd`, `codebase-design`, `diagnosing-bugs`, `code-review`, `research`, `grill-me`, `grilling`, `pr`, `retro`, `handoff`, `writing-for-agents`.
- Vendored from [backnotprop/pstack](https://github.com/backnotprop/pstack) (MIT): `how`, `why`, `technical-writing`, `typescript-best-practices`, and, on request only, `correct` and `create-formal-verification-skill`.
- Adapted from pstack to run on the fleet's agents (on request only): `interrogate`, `show-me-your-work`, `create-verification-skill`. `vendor.py` leaves these alone.
- Fleet-owned, with `gh` conventions and issue layout adapted from mattpocock/skills (off by default): `issue-tracking`.
- `principles` bundles selected principles from pstack.

Each agent's prompt names the skills it loads. `vendor.py` refreshes the vendored skills from the pinned commits; review the diff before committing. [UPDATE.md](UPDATE.md) explains how to add or update skills and records each migration.

### Project learning

Trivial tasks skip learning. For other tasks, the lead looks up lessons before planning and records outcomes after approval. The coordinator measures results from fleet evidence; missing counters stay unknown. These are agent procedures, not background telemetry.

Complex plans get one strategy comparison. Two failures on the same problem trigger one research-backed refinement before the existing escalation. Ask for an isolated experiment to compare executed alternatives. Checks, permissions, routing and arbiter approval still apply.

History lives in `.opencode/harness/`, ignored by the installer and preserved across updates. With `--no-gitignore`, ignore that directory yourself to enable recording. Remove a record to forget it. From the project root, run `bash .opencode/skills/harness-recall/history.sh debug-browser` to inspect an exact scope. Recall ranks by helped minus failed observations within 90 days, suppresses nonpositive scores and latest failures, and returns at most three lessons.

### Issue tracking

Off by default. When on, each non-trivial task gets one GitHub issue that follows it from problem to approval. It needs the [`gh` CLI](https://cli.github.com) on PATH, logged in, and a github.com `origin`. Turn it on with `Issue tracking: on (GitHub)` in the project's `project-tools` skill, or ask `lead` to track one task.

`lead` and `coordinator` do the posting, from your GitHub account. Each comment names the agent and model responsible, and who posted it.

Every post goes through a script that refuses text with an absolute path, contact details, credentials, or your user or machine name. It cannot recognise other people's or customers' names, so agents reread each post. List terms that must never appear in `.opencode/issue-denylist.txt`, one per line. With `--no-gitignore`, ignore that file yourself.

## Permissions

All permission rules live in `kit/opencode.jsonc` and apply to every agent. Agent files hold no rules: only description, mode, model and the role prompt, which says what the role may do.

The shared rules deny file access outside the project (except `/tmp`) and shell commands whose arguments point outside it: home paths, `..`, system folders, other drives under `/mnt`, and `git -C`. The list matches paths, so `cat`, `cp` or `git` inside the project still work.

They also deny `gh`, apart from viewing issues and pull requests, so that posts go through the issue-tracking script. `gh pr create` asks you first. Direct calls to `api.github.com` and `git credential` are denied. These rules apply even when issue tracking is off.

To allow one of these in a project, add a rule to `.opencode/opencode.project.jsonc` and rerun `install.py`. Overlay rules come after the kit's, so they win, and they survive updates:

```jsonc
{ "permissions": [ { "action": "shell", "resource": "cat /etc/hosts", "effect": "ask" } ] }
```

## Known limits

- The `gh` rules have not been tested in OpenCode with chained commands (`gh issue view 1 && gh issue create`). Check that before relying on them.
- The shell rules catch ordinary commands, not determined workarounds such as `python -c "open('/etc/x')"` or paths built at runtime. Only an OS sandbox enforces that fully.
- MCP servers run as separate processes; their own state files are outside these permissions.
- `opencode mcp list` may report no servers even when they work; `fleet-setup` checks them from inside a session instead.

Licence: no licence has been chosen for the kit's own files yet. Vendored skills keep their MIT licences in their folders.
