#!/usr/bin/env bash
# Mirror fleet progress to a GitHub issue, labelling each post with its actor.
# Run from the project root. See ../SKILL.md for when to use each command.
exec python3 -I -S "$(dirname -- "$0")/issue.py" "$@"
