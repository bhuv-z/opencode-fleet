---
name: harness-evaluation
description: Coordinator measures verified task outcomes and compares isolated probes for the review packet.
---

Add one compact row per executed strategy to the packet. Identify scope, strategy key, builder/model if known, revision, exact check set and runner log references. Include final passed/total checks, failed verification attempts, unresolved findings, regressions, elapsed seconds, tokens and tool calls. Use null for unavailable values, never estimates. Use only fleet records and exposed counters. Carry earlier failures through fix rounds.

Compare only like inputs and checks. Reject incomplete evidence, failed required checks, unresolved findings or regressions. Among eligible strategies prefer fewer failed attempts, then fewer tokens, then less elapsed time. Stop at a missing comparison metric; keep baseline if eligible, otherwise report uncertainty. State the decisive observation, not just the winner. An untested baseline cannot establish an improvement.

Mark which strategy reached the final tree and whether a recalled tactic helped or failed before switching. Keep raw evidence in logs, not learning records.
