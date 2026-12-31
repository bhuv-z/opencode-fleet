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

Optional, for issue tracking: the [`gh` CLI](https://cli.github.com), installed from the official repository for your distribution. The maintainers recommend the official repository over the distro community `gh` package, whose 2.45.x and 2.46.x releases are broken, and they discourage the Snap package. Debian, Ubuntu and Raspberry Pi:

```bash
(type -p wget >/dev/null || (sudo apt update && sudo apt install wget -y)) \
	&& sudo mkdir -p -m 755 /etc/apt/keyrings \
	&& out=$(mktemp) && wget -nv -O$out https://cli.github.com/packages/githubcli-archive-keyring.gpg \
	&& cat $out | sudo tee /etc/apt/keyrings/githubcli-archive-keyring.gpg > /dev/null \
	&& sudo chmod go+r /etc/apt/keyrings/githubcli-archive-keyring.gpg \
	&& sudo mkdir -p -m 755 /etc/apt/sources.list.d \
	&& echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" | sudo tee /etc/apt/sources.list.d/github-cli.list > /dev/null \
	&& sudo apt update \
	&& sudo apt install gh -y
```

Fedora, RHEL and CentOS (DNF5):

```bash
sudo dnf install dnf5-plugins
sudo dnf config-manager addrepo --from-repofile=https://cli.github.com/packages/rpm/gh-cli.repo
sudo dnf install gh
```

macOS and Linux, with Homebrew: `brew install gh`. Windows: `winget install --id GitHub.cli`. Other distributions: follow the [official install instructions](https://cli.github.com).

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

- Fleet-owned, inspired by [Harness²](https://github.com/google-research/harness2): `harness-recall`, `harness-reflection`, `harness-evaluation`, `harness-refinement`. No upstream code, plugin or model training required.
- Fleet: `fleet-workflow`, `coding-guidelines`, `fleet-docs`, `fleet-tools`, `fleet-setup`, `principles`.
- Vendored from [mattpocock/skills](https://github.com/mattpocock/skills) (MIT): `tdd`, `codebase-design`, `diagnosing-bugs`, `code-review`, `research`, `grill-me`, `grilling`, `pr`, `retro`, `handoff`, `writing-for-agents`.
- Vendored from [backnotprop/pstack](https://github.com/backnotprop/pstack) (MIT): `how`, `why`, `technical-writing`, `typescript-best-practices`, and, on request only, `correct` and `create-formal-verification-skill`.
- Adapted from pstack to run on the fleet's agents (on request only): `interrogate`, `show-me-your-work`, `create-verification-skill`. `vendor.py` leaves these alone.
- Fleet-owned, with `gh` conventions and issue layout adapted from mattpocock/skills (off by default): `issue-tracking`.
- `principles` bundles selected principles from pstack.

Agents load the skills their prompt names, the role triggers in `AGENTS.md`, and any skill their contract names; `lead` also loads a skill you ask for. `vendor.py` refreshes the vendored skills from the pinned commits; review the diff before committing. [UPDATE.md](UPDATE.md) explains how to add or update skills and records each migration.

### Project learning

Trivial fixes get direct checks. Standard work gets a short plan, independent checks and final review. Complex or high-risk work also gets plan critique and a full test run. Security rules apply at every size.

Trivial tasks skip learning. For other tasks, the lead looks up lessons before planning and records outcomes after approval. The coordinator measures results from fleet evidence; missing counters stay unknown. These are agent procedures, not background telemetry.

History lives in `.opencode/harness/`. The installer ignores this directory by default. If you pass `--no-gitignore`, ignore `.opencode/harness/` yourself or recording is skipped. Delete a record to forget it.

From the project root, run `bash .opencode/skills/harness-recall/history.sh debug-browser` to inspect an exact scope. Recall ranks by helped minus failed observations within 90 days, suppresses nonpositive scores and latest failures, and returns at most three lessons.

Complex plans get one strategy comparison. Two failures on the same problem trigger one research-backed refinement before the existing escalation. The 2h refinement is evidence-only, runs nothing extra, and does not reset the escalation limit. Ask for an isolated experiment to compare executed alternatives. Checks, permissions, routing and arbiter approval still apply.

### Issue tracking

Off by default. When on, each non-trivial task gets one GitHub issue that follows it from problem to approval. It needs Python 3.10 or newer, Bash, Unix-style filesystem and file locks, the [`gh` CLI](https://cli.github.com) installed as described in [Requirements](#requirements), and a github.com `origin`. Then run `gh auth login` in your terminal. Ensure `gh` is on the OpenCode service's PATH. Turn tracking on with `Issue tracking: on (GitHub)` in the project's `project-tools` skill, or ask `lead` to track one task.

Before tracking starts, run `bash .opencode/skills/issue-tracking/scripts/issue.sh check`. The user must run `approve` in a terminal for managed issues, or `enroll <task> <issue>` for comment-only access to an existing issue. The user can run `revoke` to withdraw access and `resolve <task> confirm|abandon` to settle an uncertain write. Agents cannot run these commands.

`lead` and `coordinator` post from your GitHub account. Posts name the responsible agent and model, and identify a different posting agent when applicable. Every post passes a privacy check for absolute paths, contact details, credentials, the local user name, and terms in `.opencode/issue-denylist.txt`. The script cannot identify other people or customer names, and it does not detect encoded, split or otherwise transformed data. Reread every post before sending it. Drafts, state, and denylist must be Git-ignored and absent from the index; `--no-gitignore` means you must ignore them yourself. Never bypass refusals or post with `gh` directly.

The script builds each post's persona frame: the acting agent's picture, a heading, a model line and a footer. The picture can show only after the install, including `.opencode/skills/issue-tracking/assets/`, is committed and pushed to the repository's default branch, and in a private repository only to a reader with access. Rendering is not guaranteed: the image may be missing or show its alt text, and the post must read without it. Only the user's A5.4 check can confirm rendering.

Issue-tracking permissions deny direct `gh` writes and the approval commands in ordinary written form. A differently written command, such as one built through a variable, may not match. These rules match command strings and paths; they do not provide an OS sandbox. The script's own guards, which refuse the approval commands when any `OPENCODE*` environment variable is set or when stdin and stdout are not terminals, are guardrails against mistakes, not isolation. Runtime locks coordinate script operations, but cannot prevent a person editing an issue between read and write. Filesystem permissions and lock behavior depend on the host. Review [issue-tracking instructions](kit/skills/issue-tracking/SKILL.md) for workflow, recovery, privacy limits, and image-format checks.

#### Live check A5.2 (user only)

The offline tests only approximate the permission matcher, so a live check remains. The user runs and authorizes it separately, in a user-controlled offline harness: a disposable checkout with no credentials, a fake `gh` that only records that it was called, the full installed permission matrix, and presence-only observations. The check walks the direct and variable forms of the approval commands with both script guards absent, so the permission rules alone decide. The harness keeps any real credential, network, approval or project state out of reach. Record presence only, never values: a command denied or not, `gh` called or not, whether any `OPENCODE*` variable or a terminal is present. No agent runs this check, asks another agent to run it, or works around a denial. A matcher gap for differently written commands may remain open. The check stays unchecked and blocks merge until the user ticks it.

## Permissions

All permission rules live in `kit/opencode.jsonc` and apply to every agent. Agent files hold no rules: only description, mode, model and the role prompt, which says what the role may do.

The shared rules deny file access outside the project (except `/tmp`) and shell commands whose arguments point outside it: home paths, `..`, system folders, other drives under `/mnt`, and `git -C`. The list matches paths, so `cat`, `cp` or `git` inside the project still work.

They also deny `gh`, apart from viewing issues and pull requests, so that posts go through the issue-tracking script. `gh pr create` asks you first. Direct calls to `api.github.com` and `git credential` are denied. These rules apply even when issue tracking is off. The rules match ordinary command text and are not an isolation boundary. A command built through variables or another workaround may avoid a match.

To allow one of these in a project, add a rule to `.opencode/opencode.project.jsonc` and rerun `install.py`. Overlay rules come after the kit's, so they win, and they survive updates:

```jsonc
{ "permissions": [ { "action": "shell", "resource": "cat /etc/hosts", "effect": "ask" } ] }
```

## Known limits

- Issue approval commands refuse any `OPENCODE*` environment variable and require stdin and stdout terminals. These checks are guardrails, not isolation or proof of who runs the command.
- `gh` rules have not been tested in OpenCode with chained commands (`gh issue view 1 && gh issue create`). Check before relying on them. `gh pr create` asks you first.
- Offline checks do not verify GitHub rendering, anchors, image loading, or private-repository image access. User-only check A5.4 remains unchecked and blocks merge. Semgrep and ShellCheck were skipped offline. The fake `gh` fixture checks scripted responses, not upstream provenance or live behavior.
- The shell rules catch ordinary commands, not determined workarounds such as `python -c "open('/etc/x')"` or paths built at runtime. Only an OS sandbox enforces that fully.
- MCP servers run as separate processes; their own state files are outside these permissions.
- `opencode mcp list` may report no servers even when they work; `fleet-setup` checks them from inside a session instead.

Licence: no licence has been chosen for the kit's own files yet. Vendored skills keep their MIT licences in their folders.
