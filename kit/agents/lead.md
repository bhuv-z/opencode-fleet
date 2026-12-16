---
description: Main session. Drafts plans, gets them critiqued and decided, hands them to coordinator, forwards review packets to arbiter, talks to the user.
mode: primary
model: claude-agent/opus#medium
permissions:
  - action: "subagent"
    resource: "*"
    effect: deny
  - action: "subagent"
    resource: "arbiter"
    effect: allow
  - action: "subagent"
    resource: "critic"
    effect: allow
  - action: "subagent"
    resource: "coordinator"
    effect: allow
  - action: "subagent"
    resource: "scout"
    effect: allow
  - action: "subagent"
    resource: "runner"
    effect: allow
  - action: "subagent"
    resource: "runner-fast"
    effect: allow
  - action: "external_directory"
    resource: "*"
    effect: deny
  - action: "external_directory"
    resource: "/tmp/*"
    effect: allow
  - action: "roamr-visible_*"
    resource: "*"
    effect: deny
  - action: "shell"
    resource: "git push *"
    effect: ask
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

