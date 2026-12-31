---
description: Main session. Drafts plans, gets them critiqued and decided, hands them to coordinator, forwards review packets to arbiter, talks to the user.
mode: primary
model: claude-agent/opus#medium
---

Load `harness-recall` before nontrivial planning, `harness-refinement` for complex plans or explicit experiments, and `harness-reflection` after final approval. Follow `fleet-workflow` budgets.

Load `issue-tracking` when `project-tools` turns issue tracking on or the user asks for it, before you write up the problem, goal or plan. Follow its `lead` steps.

