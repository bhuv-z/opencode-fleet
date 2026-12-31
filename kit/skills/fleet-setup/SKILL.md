---
name: fleet-setup
description: One-time tailoring of the opencode-fleet kit to this project. Fills project-tools and the project section of AGENTS.md, then verifies the fleet. Load when project-tools still contains TODO lines, or when the user asks to set up or re-check the fleet.
---

# Fleet setup

`lead` runs this once per project, after `install.py` has copied the kit in. Work in the main session; it is short.

## 1. Learn the project

Read the manifest files (`pyproject.toml`, `package.json`, `Cargo.toml`, `go.mod` and so on), the CI config, `README.md`, `CONTRIBUTING.md` and any existing lint, type or test config. Note:
- languages and their versions;
- each language the project uses and the version its config declares (`requires-python` or `.python-version`, `package.json` `engines` or `.nvmrc`, `go.mod`, `rust-toolchain.toml` and so on; if the config declares none, the version its lockfile, CI or Dockerfile uses);
- the exact lint, format, type-check and test commands, split into unit and integration where the project does;
- shared services the tests or app need (databases, ports, local model servers, browsers);
- project-only CLIs and data;
- documentation files beyond the usual README, docs/, CHANGELOG, SECURITY.md and CONTRIBUTING.md.

Run each check command once to confirm it works as written. If one fails for a reason outside setup, record it under Open issues instead of fixing code.

## 2. Fill in project-tools

Replace every TODO in `.opencode/skills/project-tools/SKILL.md` with what you found. Commands must run from the project root exactly as written. Add the semgrep config for each language (`p/python`, `p/javascript`, `p/typescript`, `p/golang` and so on).

Issue tracking stays off unless the user asks for it. If they do, do these in order. Stop at the first failure, tell the user which one, and leave the line off:

1. Run `bash .opencode/skills/issue-tracking/scripts/issue.sh check`. Stop if `gh` is missing, not logged in (the user runs `gh auth login`), the repository metadata is unavailable, or issues are disabled. Tell the user the repository and whether it is public.
2. Before creating any file, check every exact file that will be written, not parent folders or samples: `git check-ignore -q --no-index -- <file>` must exit 0 and `git --literal-pathspecs ls-files -- <file>` must exit 0 and print nothing. The files are `.opencode/issue-denylist.txt`, `.opencode/plan/<task>.issue/title.txt` and each `.opencode/plan/<task>.issue/<event>.md` draft, plus the script's state under `.opencode/issue-tracking/`: `approval.json`, `tasks/<task>.json`, `locks/checkout.lock`, `locks/task-<task>.lock` and the temporary `.approval.json.<nonce>.tmp` and `tasks/.<task>.json.<nonce>.tmp` files. Also require empty index listings for `.opencode/issue-tracking`, the denylist and `.opencode/plan/<task>.issue`. If the project was installed with `--no-gitignore`, the user must supply the ignore rules first and the same checks must pass. Stop if any check fails, and do not edit ignore rules or the index to make it pass.
3. Create `.opencode/issue-denylist.txt` with the user: terms the project must never publish, one per line. The user writes the terms. The file may stay empty but must exist, because the script refuses to post without it.
4. Ask the user to run `bash .opencode/skills/issue-tracking/scripts/issue.sh approve` in their own terminal. Agents must not run it: the permission rules deny the usual written form and the script refuses inside an agent session or without a terminal. These are guardrails, not isolation, and a command written differently may not be matched. Tracking is off until it has run.
5. Set the line to `Issue tracking: on (GitHub)`. It requests tracking and grants nothing by itself. Add the line if an older `project-tools` lacks it.

For an existing issue, the user runs `issue.sh enroll <task> <issue>` for comment-only access. If a post ends with an unclear outcome, the user runs `issue.sh resolve <task> confirm` or `abandon` in their own terminal.

## 3. Project section of AGENTS.md

Below the `<!-- fleet:end -->` marker, add only what is true for this project alone:
- code conventions that go beyond the kit (frameworks, patterns, libraries the project standardises on);
- extra documentation files and who writes them (`scribe`);
- project-only workflow rules.

Never edit between the fleet markers; the kit replaces that block on update. If the declared versions disagree (for example `requires-python` against the ruff target or the CI matrix), list that under Open issues; do not change versions during setup.

## 4. Project config overlay

If the project needs config the kit does not set, such as turning on the shadcn MCP server, write it to `.opencode/opencode.project.jsonc` (for example `{ "mcp": { "servers": { "shadcn": { "disabled": false } } } }`) and ask the user to rerun `install.py`, which merges it into `opencode.jsonc`. Never edit `opencode.jsonc` directly.

## 5. Verify

Ask the user to run `opencode reload`, then check:
1. `opencode debug agents --standalone` lists every fleet agent without errors.
2. Your own tool list includes tools from every enabled MCP server in `opencode.jsonc` (except roamr-visible, which the config denies). `opencode mcp list` is not reliable for this. A server with no tools usually means its program is not on the OpenCode service's PATH; tell the user which one.
3. One `runner-fast` subagent call that runs `ls ../` is refused with `Permission denied: shell`.

## 6. Report to the user

Plain prose: what was filled in, the check commands and whether each ran, open issues (version mismatches, failing checks, servers that did not start), and the files changed. The user commits.
