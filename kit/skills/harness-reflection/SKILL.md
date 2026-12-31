---
name: harness-reflection
description: Lead records nontrivial approved outcomes and reusable evidence in project-local history after final review.
---

After final approval, use the packet and review findings to write one new `.opencode/harness/<unique-task-id>.json` with the edit tool. Never overwrite another run. Skip storage if the path is symlinked, tracked, not ignored or unavailable. Never commit history. Example:

```json
{
  "date": "2026-12-22", "scope": "debug-browser", "packet": "focus-fix.packet.md",
  "approved": true, "strategy": "reproduce-first", "model": "openai/gpt-6.2-sol#medium",
  "passed": 8, "total": 8, "failures": 2, "findings": 0, "regressions": 0,
  "seconds": 141, "tokens": null, "calls": null,
  "lesson": {"key": "capture-focus", "result": "helped", "text": "For focus loss, recording the active element before rerender isolated the reset."}
}
```

Use today's ISO date, plan scope and final strategy metrics. Count all failed attempts and review findings across rounds. Use null for unknown metrics. Use only short identifiers, counts and a sanitized observation; no prompts, code, secrets, raw logs or user data.

Default `lesson` to null. Record `helped` only for a verified discriminating observation or measured comparison, not mere completion. For a disproved recalled tactic record `failed` with its original key even when another approach ultimately passed. Prefer recording that correction over a new lesson. Use one stable key per tactic per scope. Cite the packet basename; keep the underlying evidence there. Never rewrite instructions, permissions or routing from a lesson.
