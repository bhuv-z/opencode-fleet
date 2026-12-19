# AGENTS.md

Instructions for agents working on this repository: the opencode-fleet kit itself, not a project it is installed into.

## Layout

- `kit/`: what `install.py` copies into each project. `kit/AGENTS.core.md` is the block installed into each project's `AGENTS.md`. It is not this file.
- `kit/agents/`: role agents. `kit/skills/`: skills. `kit/opencode.jsonc`: all permission rules.
- `templates/`: files copied once into a project, then owned by it.
- `install.py`: installs or updates the kit in a project. `vendor.py`: fetches third-party skills at pinned commits.

## Skills: migrating, adding or updating

Before you add, vendor, adapt, update or remove any skill, read [UPDATE.md](UPDATE.md) and follow it. It covers the sources and pinned commits, the three ways a skill enters the kit, OpenCode's format rules, the fleet constraints a skill must meet, how to wire a skill into agent prompts, how to verify, and the migration log you must add an entry to.

## Conventions

- Text files use LF line endings and UTF-8.
- Never edit vendored files by hand. Change the pin or pick in `vendor.py` and rerun it, or follow UPDATE.md to adapt the skill.
- Keep `README.md` in step with what the kit ships.
