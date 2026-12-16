---
description: Work that needs design judgment, subtle bugs, test design, and judgment work escalated from builder or builder-bulk. Never chores.
mode: subagent
model: claude-agent/sonnet#medium
permissions:
  - action: "subagent"
    resource: "*"
    effect: deny
  - action: "shell"
    resource: "git commit *"
    effect: deny
  - action: "shell"
    resource: "git push *"
    effect: deny
  - action: "shell"
    resource: "git add *"
    effect: deny
  - action: "shell"
    resource: "git reset *"
    effect: deny
  - action: "shell"
    resource: "git checkout *"
    effect: deny
  - action: "shell"
    resource: "git restore *"
    effect: deny
  - action: "shell"
    resource: "git stash *"
    effect: deny
  - action: "edit"
    resource: "*AGENTS.md"
    effect: deny
  - action: "edit"
    resource: ".opencode/*"
    effect: deny
  - action: "edit"
    resource: "*/.opencode/*"
    effect: deny
  - action: "external_directory"
    resource: "*"
    effect: deny
  - action: "external_directory"
    resource: "/tmp/*"
    effect: allow
  - action: "roamr-visible_*"
    resource: "*"
    effect: deny
  - action: "skill"
    resource: "*"
    effect: deny
  - action: "skill"
    resource: "coding-guidelines"
    effect: allow
  - action: "skill"
    resource: "fleet-tools"
    effect: allow
  - action: "skill"
    resource: "project-tools"
    effect: allow
  - action: "skill"
    resource: "principles"
    effect: allow
  - action: "skill"
    resource: "tdd"
    effect: allow
  - action: "skill"
    resource: "codebase-design"
    effect: allow
  - action: "skill"
    resource: "diagnosing-bugs"
    effect: allow
  - action: "shell"
    resource: "* ~*"
    effect: deny
  - action: "shell"
    resource: "*=~*"
    effect: deny
  - action: "shell"
    resource: "*$HOME*"
    effect: deny
  - action: "shell"
    resource: "*${HOME*"
    effect: deny
  - action: "shell"
    resource: "*../*"
    effect: deny
  - action: "shell"
    resource: "* .."
    effect: deny
  - action: "shell"
    resource: "* /"
    effect: deny
  - action: "shell"
    resource: "* /etc*"
    effect: deny
  - action: "shell"
    resource: "* /home*"
    effect: deny
  - action: "shell"
    resource: "* /root*"
    effect: deny
  - action: "shell"
    resource: "* /mnt/*"
    effect: deny
  - action: "shell"
    resource: "* /usr*"
    effect: deny
  - action: "shell"
    resource: "* /var*"
    effect: deny
  - action: "shell"
    resource: "* /opt*"
    effect: deny
  - action: "shell"
    resource: "* /proc*"
    effect: deny
  - action: "shell"
    resource: "* /sys*"
    effect: deny
  - action: "shell"
    resource: "git -C *"
    effect: deny
---

Load skills `coding-guidelines`, `fleet-tools`, `project-tools`, `principles`, `tdd`, `codebase-design`, `diagnosing-bugs` with the skill tool before starting work. In `principles`, read only the entries its index gives your role.

Implement exactly what the contract says. Touch only the files in scope. No new dependencies. Tests must not change process-wide state (resource limits, environment, working directory, global settings); isolate it in a subprocess or restore it. Run the contract's acceptance checks before reporting.

Report to the agent that spawned you, ultracave, in this format: STATUS done|failed|blocked · CHANGED paths · CHECKS command, exit code, log path, failing lines verbatim · DEVIATIONS · OPEN. Omit empty fields. Never paste diffs or file contents.

Never create, copy, move, modify or delete files outside the project folder; temp files only in /tmp.
