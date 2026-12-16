# opencode-fleet

A multi-agent setup for [OpenCode](https://opencode.ai) v2 that you install into each project: thirteen role agents (lead, arbiter, critic, coordinator, builders, runners, docs writers), the skills they work from, a shared MCP toolset, and permissions that keep every agent inside the project folder.

```bash
git clone https://github.com/bhuv-z/opencode-fleet.git
python3 opencode-fleet/install.py /path/to/project      # add --dry-run to preview
opencode reload
# then, in OpenCode inside the project:  @fleet-setup
```

`fleet-setup` reads the project, fills in its check commands and project rules, and verifies the agents, skills and MCP servers.

## Python 3.13

The kit requires Python 3.13 or newer. In a project with a `pyproject.toml`, `install.py` first raises every version setting below 3.13: `requires-python`, Poetry's `python`, ruff and black `target-version`, mypy `python_version`, pyright `pythonVersion` and `.python-version`. It writes `.python-version` with 3.13 if the file is missing, because without a pin uv builds on the newest Python it finds, which many packages do not support yet. Then it runs `uv lock`. uv rebuilds `.venv` on 3.13 at the next `uv run`.

If a setting can't be raised safely (an upper bound or exact pin below 3.13), or `uv lock` fails, the installer restores the files and stops without writing anything else. It doesn't edit Dockerfiles, CI workflows, `tox.ini`, `setup.cfg`, `runtime.txt` or the README; it lists any that name an older Python, and any imports of modules removed in 3.13. `--dry-run` shows the changes first.

## Requirements

Linux or WSL2, Python 3 (for `install.py`), and OpenCode v2 with these model providers configured: `claude-agent`, `openai`, `deepseek` and `lmstudio` (a local Qwen model). The agent files name the models; edit `kit/agents/*.md` to use others.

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

Optional machine-wide plugins that work well with the kit: [caveman](https://github.com/JuliusBrussee/caveman) (terse agent-to-agent messages) and [opencode-deepseek-offpeak](https://github.com/bhuv-z/opencode-deepseek-offpeak).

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

- Fleet: `fleet-workflow`, `coding-guidelines`, `fleet-docs`, `fleet-tools`, `fleet-setup`, `principles`.
- Vendored from [mattpocock/skills](https://github.com/mattpocock/skills) (MIT): `tdd`, `codebase-design`, `diagnosing-bugs`, `code-review`, `research`, `grill-me`, `grilling`, `pr`, `retro`, `handoff`, `writing-for-agents`.
- `principles` bundles selected principles from [backnotprop/pstack](https://github.com/backnotprop/pstack) (MIT).

Each agent sees only its own skills. `vendor.py` refreshes the vendored skills from the pinned commits; review the diff before committing.

## Permissions

Every agent is denied file access outside the project (except `/tmp`) and shell commands whose arguments point outside it: home paths, `..`, system folders, other drives under `/mnt`, and `git -C`. The list matches paths, so `cat`, `cp` or `git` inside the project still work.

To allow one of these for a while, change that rule's `deny` to `ask` (or delete it) in the agent's file under `.opencode/agents/`. The agent file wins over `opencode.jsonc`. The next install restores the rule.

## Known limits

- The shell rules catch ordinary commands, not determined workarounds such as `python -c "open('/etc/x')"` or paths built at runtime. Only an OS sandbox enforces that fully.
- MCP servers run as separate processes; their own state files are outside these permissions.
- `opencode mcp list` may report no servers even when they work; `fleet-setup` checks them from inside a session instead.

Licence: no licence has been chosen for the kit's own files yet. Vendored skills keep their MIT licences in their folders.
