# Issue tracking recovery protocol, S6 and S7 post format

This is the interface for offline S6 fixtures and implementation, with the S7
persona post format frozen in "Post format (S7)". S7 replaces only the S6
attribution bytes and adds basis and legacy-state rules. Identity, `scope`,
`op_id`, the payload formula, markers, JSON, lookup routes, reconciliation,
`resolve` and the zero retry budget are unchanged S6 rules. R1 clarifies
setup, private destinations, terminal enrollment, S4 checks, pre-dispatch
rollback, active managed targets, and the checklist and envelope rules for
managed body edits. Round 2 decisions 2, 4–6 and 9 apply. The retry budget is
**zero**. This document does not authorize a live GitHub test.

## Setup, private destinations and terminal enrollment (R1)

### Read-only setup preflight

`issue.sh check` uses the existing checkout-root, environment-override and
github.com origin checks. Read typed repository metadata via
`gh api --hostname github.com repos/<owner>/<repo>`: positive integer `id`,
valid `full_name` and `visibility`, consistent boolean `private`, and boolean
`has_issues`.
If issues are disabled, refuse before the identity lookup. Otherwise read
`gh api --hostname github.com user` and require a JSON object with a string
`login` matching `[A-Za-z0-9][A-Za-z0-9_.\[\]-]{0,63}` in full. Use the same
strict JSON response boundary as the mutation gate. Repository visibility or
an authenticated-looking configuration does not prove current identity.

Ready is exit `0`, empty stderr, and exactly the existing stdout line
`repo=<full_name> visibility=<visibility> issues_enabled=True\n`. Do not print
the login. The following refusals exit `1` with empty stdout. Each stderr
message below has the literal prefix `issue.sh: ` and one final LF.

| Condition | Stderr message |
| --- | --- |
| Missing `gh` | `gh is not installed` |
| Unavailable repository metadata | `cannot read from GitHub` |
| Malformed repository metadata | `unexpected response from GitHub` |
| Issues disabled | `issues are disabled for this repository` |
| Unavailable or malformed current identity | `cannot verify the current GitHub login` |

Setup stops on any refusal, leaves tracking off and does not create a
denylist, draft, lock or state file or request approval. A ready result also
creates nothing and grants nothing. Setup still needs private-path checks
and explicit user consent. Report the failed check, not raw GitHub output.

### Private file paths

Use the checkout-relative destinations below. Substitute the validated
task and event the operation actually uses, not an example task, guessed
target or parent-directory probe. `open` uses its CLI draft selector, not
the `create` receipt event. `update` and `comment` use the selected body
only. `tick` and `close` use stored state and do not select a draft.

| File | Actual destination |
| --- | --- |
| Open title | `.opencode/plan/<task>.issue/title.txt` |
| Selected draft body | `.opencode/plan/<task>.issue/<event>.md` |
| Denylist | `.opencode/issue-denylist.txt` |
| Approval | `.opencode/issue-tracking/approval.json` |
| Task state | `.opencode/issue-tracking/tasks/<task>.json` |
| Checkout lock | `.opencode/issue-tracking/locks/checkout.lock` |
| Task lock | `.opencode/issue-tracking/locks/task-<task>.lock` |
| Approval temporary | `.opencode/issue-tracking/.approval.json.<nonce>.tmp` |
| Task temporary | `.opencode/issue-tracking/tasks/.<task>.json.<nonce>.tmp` |

Each `<nonce>` is the actual 16-character lowercase hex suffix chosen for
that same-directory write. Choose it before checking the path. A name
collision is not permission to use an unchecked replacement name. Pending,
result, consent changes and restoration use the same destination checks;
there is no generic system temporary directory fallback.

From the checkout root, before drafting or creating the denylist, run both
checks for each known file involved, including not-yet-existing files:

```sh
git check-ignore -q --no-index -- "$path"
git --literal-pathspecs ls-files -- "$path"
```

The first command must exit `0`. The second must exit `0` and print nothing.
Also require empty successful index listings for `.opencode/issue-tracking`,
the denylist and the selected `.opencode/plan/<task>.issue` tree, where
applicable. Keep those broad index checks; they do not replace per-file
ignore checks. With `--no-gitignore`, the user supplies the ignore rules
before setup or drafting and runs the same checks. The default installer
rules are not a substitute for checks either. If a check fails, stop
before writing private content or staging it. Do not edit ignore rules or
the index to make a refusal pass. A sample temporary name does not prove
another name is ignored: the runtime checks the actual basename once chosen.

Check known destinations before any file creation for that operation.
Select dynamically derived task paths under the checkout lock and check
them before task lock, state or temporary creation. Any checkout lock
creation first checks its own exact destination. Check each concrete
temporary and its destination before creation or replacement. Keep
descriptor-relative no-follow access, stable lock inodes and lock order.
Immediately before mutation dispatch, after the final metadata and identity
reads and current denylist checks, recheck the exact participating paths,
including concrete temporary paths still in use or reserved for the result.
Use the checked result name, and recheck it before creation after dispatch.
A failure before dispatch stops dispatch. Check the index first. Exit `1`
with empty posting stdout and a fixed stderr line:
`issue.sh: a private local path is tracked by Git or Git cannot be read\n`
for index output or error, or `issue.sh: a private local path is not ignored by Git\n`
for a failed ignore check. Do not echo paths or raw Git output.

If prior task state exists, stage its exact bounded bytes in a checked,
durable rollback temporary under the same locks before replacing that task
with pending. This permits a late ignore/index refusal to restore the
already-present task entry without creating a new unchecked temporary or
re-running the failed gate. With prior absence, remove only the new task
entry as specified under "Pending state and receipts". Do not change
unrelated state or the index. Clean up the unused rollback temporary on
normal completion or refusal. A crash does not authorize replay or use of
a leftover temporary as task state. If restoration fails, exit `1` with
`issue.sh: cannot restore local task state\n`. Never roll back a possible
dispatch. An unsafe post-dispatch result destination leaves pending for
reconciliation. Git checks are observations, not a lock on ignore rules or
the index. They cannot prevent an independent process from changing either
after the last check.

Revoke still waits for in-flight writes and needs neither network nor a
denylist, even when drafts are missing or not ignored. Check only its local
state paths, including the concrete lock, task records and temporaries it
uses. Preserve tombstones, pending evidence and old-generation isolation.
Do not bypass an unsafe local state destination or report success for
an incomplete revoke. Local state safety and network independence are
separate requirements.

### Enrollment terminal bytes

Keep the terminal and agent-session guards, pending precedence, exact numeric
target verification and comment-only grant. After validating the direct
issue response and matching its positive number to the requested number,
reject any title with a Unicode `Cc`, `Cf`, `Zl` or `Zp` code point before
printing anything from the response or prompting. This covers C0/C1,
DEL, escape, terminal line breaks and bidi controls. Exit `1`, empty
stdout, and `issue.sh: issue title contains unsafe terminal characters\n`
on stderr. No grant or GitHub mutation is made.

For a safe title, display these bytes in order. `\n` denotes LF before
terminal line processing and `\x20` denotes one ASCII space. The title
value is a single double-quoted UTF-8 JSON string with normal quote and
backslash escaping and no ASCII-only conversion. `<N>` is canonical ASCII
decimal from the verified response, not the spelling from argv.

```text
Issue number: [#<N>]\n
Issue title: <JSON string>\n
Type the issue number to allow comments:\x20
```

The prompt has one trailing space and no LF. Keep the existing confirmation
comparison and final gate. Wrong input exits `1` with
`issue.sh: not enrolled\n` on stderr and only the display and prompt on
stdout. Success exits `0`, empty stderr, and appends `enrolled\n` after
grant persistence. No title can create another number or prompt line.

### Fixture and documentation migration

- Freeze ready, disabled, invalid metadata, and unavailable/malformed
  identity exit/stdout/stderr bytes. Exercise the complete fake `gh` argv
  log, not just `reads`, which counts numeric issue lookups only. Assert
  no setup files on refusal and no authority from ready preflight alone.
- Add old-three-probes-only, individually negated title, event, state,
  lock and temporary destinations, and separately indexed files that still
  match `--no-index`. Include a real dynamic task and a concrete nonce
  (fixture-side interception if needed), a late rule change after pending
  for prior absence and prior bytes, and positive ignored/untracked
  controls. Assert refusal bytes, destination absence or exact prior
  bytes, no leaked temporary on normal refusal, and zero attempted and
  applied writes. Rerun rollback, uncertain dispatch and offline revoke
  fixtures without relaxing their checks. Include revoke without a valid
  denylist or ignored drafts and preserve the in-flight wait assertion.
- In a disposable, isolated PTY with fake `gh`, compare exact no-echo stdout
  and separate stderr. For the current PTY runner, use CRLF for each display
  LF; stderr is captured separately and keeps LF. Test a quoted title with
  a different number in its text, wrong confirmation, and a synthetic title
  with line breaks and terminal controls with otherwise correct input.
  For the unsafe title, require no response bytes or spoofed prompt even
  with correct confirmation input. Prove no grant after refusal. Keep
  `attempted` and `applied` empty for enrollment itself.
- Extend `tests/issue-tracking/install_check.sh` from the three old probes
  to these locations, including `--no-gitignore` with missing rules and with
  valid user rules. Pin the new display bytes in enrollment fixtures,
  including `cases/consent/enroll-wrong-confirmation.json`. The existing
  fixture runner can compare exact bytes. Add fixtures before changing
  `kit/skills/issue-tracking/scripts/issue.py`.
- Update `kit/skills/issue-tracking/SKILL.md`, `kit/skills/fleet-setup/SKILL.md`
  and `README.md` with the exact checks, setup refusal behavior and
  separate number and title. Repeat W1 against the frozen interface.
  No fixture, runtime, installer or guidance change belongs in this
  protocol-only step.

## Identity and bytes

Use the existing checkout identity. Obtain the canonical absolute Git toplevel
as filesystem bytes, and take `st_dev` and `st_ino` from a no-follow stat of its
`.git` entry, not from the project directory. `checkout_id` is lowercase hex
SHA-256 of `path_bytes || NUL || ascii(device) || NUL || ascii(inode)`.
Integers in identities are unsigned base-10 without leading zeros, except `0`.
Host is `github.com`; repository and issue object IDs and issue numbers are
positive JSON integers, not booleans, strings or floating point numbers.

For operation records, `F(bytes)` is the ASCII decimal byte length without
leading zeros, followed by ASCII `:`, followed by exactly those bytes.
`frame(fields)` concatenates `F` of every field in the given order. Use strict
UTF-8 for text, with no BOM, and ASCII decimal for numeric fields. An absent
issue number or object ID is the empty field. There are no implicit separators,
line endings, case folds or Unicode normalization.

```
scope = [checkout_id, "github.com", repo_id, login, generation, task,
         binding_kind, issue_number_or_empty, issue_id_or_empty]
op_id = hex_sha256(frame(["fleet-issue-op-v1", *scope, operation, event]))
payload_sha = hex_sha256(frame(["fleet-issue-payload-v1", *scope, operation, event,
                               title, body, step, state, reason]))
```

`generation` is the approval generation. `binding_kind` is exactly `unbound`
for `open` and `<mode>/<binding_id>` otherwise. A comment-only `binding_id`
is a fresh 32-digit lowercase hex identifier persisted at each explicit
enrollment, even when enrolling the same issue again after a task tombstone.
A managed `binding_id` is the 64-digit creation `op_id`.

Operation names and payload fields are fixed below. All unlisted fields are
empty, including `title` for a body-only PATCH.

| Operation | Event | Populated payload fields |
| --- | --- | --- |
| `open` | `create` | `title`, `body` |
| `comment` | explicit event argument | `body` |
| `update` | explicit event argument | `body` |
| `tick` | step ID | `body`, `step` |
| `close` | `close` | `state=closed`, `reason=completed` or `not_planned` |

`open <task> <actor> <event>` uses `<event>.md` as the draft selector, not
the creation event identity. `tick <issue> <step-id>...` processes steps in
argument order, one event and at most one PATCH per step. Validate every step
argument before processing any; stop at the first refusal or ambiguity.
Task slugs stay lowercase. Events and steps match
`[A-Za-z0-9][A-Za-z0-9-]{0,63}`. Validate actor names and path segments before
traversal. The CLI spelling `not-planned` maps to API and payload
`not_planned`; `completed` is unchanged.

Acquire input once by bounded descriptor read. Reject over-cap reads, NUL,
invalid UTF-8 and read errors before using text. Keep the 64 KiB input cap.
After raw S4 checks, replace CRLF with LF and strip trailing LFs as at S5.
Use the resulting title and the complete outbound human text as payload
fields. The human text is the full render defined in "Post format (S7)"
below: header, draft, footer and carried checklist ticks. The S6 attribution
lines (`Opened by <label>` and `<label>[, posted by ...] · <event>`) are
obsolete and have no byte contract. Internal renders use LF. Remove only the
exact protocol suffix when projecting a stored managed body to marker-free
text. Refuse drafts that supply a protocol marker themselves.

After hashing, append exactly `\n\n` and the applicable marker suffix. Do not
append a final LF. Place the creation marker first when both lines apply:

```
<!-- fleet-issue v=1 task=<task> op_id=<op_id> payload_sha=<payload_sha> -->
<!-- fleet-event v=1 task=<task> op=<operation> op_id=<op_id> payload_sha=<payload_sha> -->
```

An open has only its creation marker. A comment has only its event marker.
Update and tick keep the original creation line byte-for-byte and add one
event marker for the current write, replacing the previous event marker.
Close does not edit the body or add a marker. Run the full privacy checks
against final title/body bytes, including markers, before dispatch. Send the
validated snapshot as compact UTF-8 JSON without an added newline, literal
non-ASCII text, and keys in this order: open `title,body`; comment/update/tick
`body`; close `state,state_reason`. Use `gh api --hostname github.com --method
<METHOD> --input - <endpoint>` with the S5 numeric repository routes. Do not
put draft text, markers or close reasons in argv.

Fixtures derive expected bytes independently. After fixture checkout creation,
read its real path and `.git` device/inode directly; take repo ID, login,
generation, binding ID, issue IDs, and text from fixture inputs. Seed any
otherwise random IDs on the test side or capture them from the authorized
consent setup before exercising the operation. Do not derive expected bytes
from a production helper, pending record, receipt, request log or echo of
stdin. Use independently computed length frames, marker lines and JSON bytes
for both fake responses and expected stdin. S7 adds: the human bytes of every
compared body come from fixture-owned text, handwritten left/right goldens
or a test-side migration helper that never imports or reads production code,
output, captured writes or state. The side table, parent table, asset table
and model grammar are transcribed into the fixture from this document, never
imported. Parent comment IDs come from fixture-defined fake responses. Models
are fixture-owned values such as `synth-model-9`. Migrate every compared body:
setup, remote seeds, fake replies, pending, `resolve`, recovery and refusal
paths.

## Post format (S7)

All rules here are exact. "Refuse" means a nonzero exit with a fixed
diagnostic that never echoes the offending value, and **zero attempted
writes**. Every refusal below happens before pending is persisted unless it
says otherwise.

### Inputs and order

For `open` and `comment`, validate CLI shape and identifiers before traversing
paths. Read the mandatory denylist and acquire bounded actor and draft inputs.
Extract raw model values, then run S4 on each raw field in the order below,
before model trimming or grammar, title or draft normalization, and authority
checks. Then validate the normalized inputs, take the locks, run `prepare()`
and validate the binding. Choose the parent and render only at the normal
S7 step. Apply the locked dispatch sequence in "Privacy" and "Pending state
and receipts".

`update` checks raw fields when it loads the draft, before normalizing it.
Do not move this read ahead of S6 pending precedence or the S7 local
legacy/envelope refusals. A same-event pending comparison that needs the
draft uses the same raw checks, before reconciliation. For `tick`, validate
all step identifiers up front as at S6, but apply the raw check to each step
that would render a new write, before editing the body and within that
step's lock and state checks. Do not read draft or actor files for `tick`.

The actor ID and any `--via` poster ID match the existing actor slug rule.
Each actor file is `.opencode/agents/<id>.md`, read by the existing bounded
no-follow read. A missing or unreadable file for the actor or poster is a
refusal, never an avatar fallback. `--via` absent, or naming the same actor,
shows no `posted by`. `--via` naming a distinct actor reads and validates the
poster file the same way and shows `posted by <b>poster</b>`; the poster's
model is validated but never displayed. Only the speaking actor's model is
displayed.

### Model grammar

The model is the value of the first line of the actor file that starts with
the exact bytes `model:` (split on LF only; later `model:` lines are ignored).
Take the bytes after `model:`; drop leading spaces and tabs and trailing
spaces, tabs and one or more CR. If there is no such line, or the value is
empty, the displayed model is `model not set`. Otherwise the value must fully
match this ASCII regex, else refuse (`invalid model identifier`):

```
[A-Za-z0-9][A-Za-z0-9._/@#+-]{0,127}
```

It covers `openai/gpt-6.3-astra#medium`, `claude-agent/sonnet#medium`,
`lmstudio/qwen4-35b-a3b@q6_k_xl` and `synth-model-9`. Quotes, backticks,
angle brackets, ampersand, colon, `%`, `*`, `~`, `\`, whitespace inside the
value, controls (including VT and FF) and non-ASCII refuse. A validated model
appears only as footer text; it is never placed in an attribute.

### Asset map

`ASSET[actor]` is the file name stem; the PNG lives at
`.opencode/skills/issue-tracking/assets/<stem>.png`. Exactly these 13 actors
map to these 12 files (both judgment IDs share one file); any other valid
actor has no image and omits only the `<img>` block:

| Actor | Stem |
| --- | --- |
| `arbiter` | `arbiter` |
| `builder` | `builder` |
| `builder-bulk` | `builder-bulk` |
| `builder-judgment-claude` | `builder-judgment` |
| `builder-judgment-gpt` | `builder-judgment` |
| `coordinator` | `coordinator` |
| `critic` | `critic` |
| `lead` | `lead` |
| `runner` | `runner` |
| `runner-fast` | `runner-fast` |
| `scout` | `scout` |
| `scribe` | `scribe` |
| `visual` | `visual` |

`planner` is not shipped. The mapping is exact and case-sensitive; there is no
fallback or fuzzy match.

Image URL, built only from the approved, gated repository `full_name`
(`owner/name`), never from agent text or the draft:

```
https://github.com/<owner>/<name>/raw/HEAD/.opencode/skills/issue-tracking/assets/<stem>.png
```

Both path segments must be non-empty, match `[A-Za-z0-9_.-]+`, and not be `.`
or `..`; otherwise refuse before pending. This is the only host and path form
the script builds.

### Side and parent table

An event name matches a row only by case-sensitive full match. `N` is
`[1-9][0-9]*` (no sign, no leading zero). `S` is the existing event grammar
`[A-Za-z0-9][A-Za-z0-9-]{0,63}`. Rows do not overlap. Anything else
(`decision-01`, `decision-0`, `Decision-1`, `batch-1a`, `step-`, `done-1`,
`stuck`) is an "other event": left, no parent.

| Post | Side | Parent candidates, in order |
| --- | --- | --- |
| Issue body (`open`, `update`) | left | none |
| `critique-N` | left | none |
| `decision-N` | right | `critique-N` (same `N`) |
| `breakdown` | left | none |
| `step-S` | right | `breakdown` |
| `batch-N` | right | `breakdown` |
| `escalation-S`, `stuck-S` | right | `step-S` (same `S`), then `breakdown` |
| `plan-change-N`, `review-N`, `done` | left | none |
| any other event | left | none |

Parent choice applies to comments only. After `prepare()` and binding
validation, under the task lock, for each candidate in order, look up
`operation_id(scope, "comment", candidate)` in the current record's receipts
using the exact current scope. A candidate qualifies only if that receipt has
`status=confirmed`, `operation=comment`, `event=candidate` and a positive
integer `comment_id` of at most 12 decimal digits. Pending, abandoned,
other-operation, other-scope, earlier-enrollment and receipt-less candidates
never qualify. There is no remote lookup. The first qualifying candidate is a
**link**. If none qualifies the parent is **plain text**: the last candidate
for `escalation-S` and `stuck-S` is `breakdown`; for the others it is their
only candidate. Left rows have **no parent**. Plain `critique-N` is used for
a missing `decision-N` parent.

Link threshold, derived from S4 and not chosen: the S4 "ID or card number"
rule blocks a digit run of 13 to 19 digits. The raw anchor
`#issuecomment-1234567890123` (13 digits) triggers it; 12 digits pass.
Probe: `run/S7a-2/probe.log` (S7a-1 `check.log` shows the same pair). A linked
comment ID therefore has at most 12 digits (`1` to `999999999999`). A
qualifying receipt with 13 or more digits is **never linked**; the parent is
plain text (`[PARENT, null]`) and the post is not refused. Do not widen S4,
reformat the anchor or truncate the ID. Fixtures need one 12-digit linked case
and one 13-digit plain-text case, both with S4 on the final bytes.

### Bytes

Concatenate with LF only; no trailing LF. `[x]` is optional.

```
IMG   = '<img src="' URL '" alt="' ACTOR '" width="140" align="' SIDE '">'
HEAD  = [IMG '\n\n'] '### ' EMOJI ' ' UPPER ' · `' DISPLAY '`' '\n' [SUB '\n'] '\n'
TAIL  = '\n\n<br clear="all">\n\n---\n<sub>🔩 <i><b>Model:</b> ' MODEL
        '</i> · <b>unit</b> <code>' ACTOR '</code></sub>'
HUMAN = HEAD DRAFT TAIL
```

- `SIDE` is `left` or `right`. `alt` is the actor ID exactly, plain text,
  never the stem. `width` is always `140`; attribute order and double quotes
  are fixed. There is no CSS, table, wrapper element or `<p></p>`.
- `EMOJI` is U+2699 U+FE0F for left and U+21A9 U+FE0F for right. The footer
  mark is U+1F529. `·` is U+00B7 with one space on each side.
- `UPPER` is the ASCII uppercase of the actor ID. `DISPLAY` is `create` for
  `open` and `update`, otherwise the comment event name.
- `SUB` is `<sub>` PARTS `</sub>`, with PARTS joined by ` · ` from, in this
  order: the parent part, then the poster part. Parent part: link is
  `re: <a href="#issuecomment-<ID>">PARENT</a>`; plain text is `re: PARENT`
  (`PARENT` is the candidate event name). Poster part:
  `posted by <b>POSTER</b>`. With no parts there is no `SUB` line, and HEAD is
  the heading line, `\n`, `\n`. The `---` is always preceded by a blank line.
- `DRAFT` is the S5-normalized draft (CRLF to LF, trailing LFs stripped), with
  its own blank lines, `---` and leading bytes untouched. The renderer never
  splits, trims or reflows it. Every block above is separated by a blank line.
- `MODEL` is the validated value or `model not set`.
- An unmapped valid actor omits `IMG` and the following blank line, keeps
  `<br clear="all">`, and keeps everything else.

Worked example (fixture values, not production output). Left, `open`, actor
`lead`, model `synth-model-9`, repository `acme/widgets`, draft `Body.`:

```
<img src="https://github.com/acme/widgets/raw/HEAD/.opencode/skills/issue-tracking/assets/lead.png" alt="lead" width="140" align="left">

### ⚙️ LEAD · `create`

Body.

<br clear="all">

---
<sub>🔩 <i><b>Model:</b> synth-model-9</i> · <b>unit</b> <code>lead</code></sub>
```

Right, comment `decision-1`, actor `arbiter`, `--via lead`, confirmed
`critique-1` with comment ID 4242, draft `Text.`:

```
<img src="https://github.com/acme/widgets/raw/HEAD/.opencode/skills/issue-tracking/assets/arbiter.png" alt="arbiter" width="140" align="right">

### ↩️ ARBITER · `decision-1`
<sub>re: <a href="#issuecomment-4242">critique-1</a> · posted by <b>lead</b></sub>

Text.

<br clear="all">

---
<sub>🔩 <i><b>Model:</b> synth-model-9</i> · <b>unit</b> <code>arbiter</code></sub>
```

Hash the full marker-free HUMAN (with the open `title`) by the existing
payload formula, then append the S6 suffix. `op_id` inputs, marker lines,
suffix, JSON and argv are unchanged. For `open` the human text is a left
`create` render by the opening actor and has no parent or poster.

### Update and tick

`update` retains the creation envelope. The envelope is `HEAD` and `TAIL` as
stored in the basis of the confirmed creation receipt; the new text is
`HEAD` + new normalized draft + `TAIL`, with confirmed ticks reapplied as
specified below. Never locate the envelope by searching or splitting the
draft or the body for `---`, blank lines or headings.

For both `update` and `tick`, after S6 pending precedence but before any
`gh` call for the requested edit (including metadata), validate the envelope
locally. The last confirmed marker-free human body must start with the exact
stored `HEAD` and end with the exact stored `TAIL`. Valid basis shape alone
is not enough. If either boundary mismatches, refuse with a fixed diagnostic
without changing task state, persisting an intent or attempting a write.
This check also precedes receipt success for the requested edit. Pending
comparison and reconciliation keep their existing precedence and use stored
expectations; if reconciliation completes, check the resulting snapshot
before proceeding with a new edit. On a legacy creation receipt both
commands refuse as specified in "Legacy (pre-S7) state".

Require a current managed binding for the requested issue. After the local
checks above and the live gate, prove the exact open target as specified in
"Active managed targets", even for a confirmed edit event. A closed target
refuses before any new intent or PATCH. Before a new edit, also compare the
entire live body to the last confirmed body, including its markers and ticks.

Use the existing checklist line grammar and exact, case-sensitive step ID.
A new `tick` requires exactly one match for its target ID in the last
confirmed body. Multiple matches are ambiguous, even if one is already
checked; refuse without completing any of them or recording an intent for
that step. A successful tick changes only the matched checklist bytes and
replaces only the applicable event marker line; the envelope bytes and
creation line stay identical. Header and footer contain no checklist line.
Repeating a step argument does not create a second event: once confirmed, the
same step and scope use the existing receipt, never a second PATCH. This
does not change the stop rule for refusals or ambiguity.

A new `update` requires exactly one checklist match in the replacement
draft for each confirmed tick of the current managed binding. Refuse if a
confirmed ID is missing or ambiguous; do not silently drop it or reapply it
to several rows. Refusal leaves the last confirmed snapshot, receipts and
tick basis unchanged and does not consume the update event. On success carry
all those ticks forward and store that set in the update basis. A same-event
retry still compares against its own stored basis, not ticks confirmed
later; changed input still refuses.

### Basis and repeatability

`basis` is stored in pending and carried into the receipt. Shapes (S7 / legacy
S6 in parentheses where different):

| Operation | Basis |
| --- | --- |
| `open` | `[HEAD, TAIL]` (legacy `null`) |
| `comment` | `[parent_event_or_null, comment_id_or_null]` (legacy `null`) |
| `update` | `[HEAD, TAIL, ticks]` (legacy `[attribution_line, ticks]`) |
| `tick`, `close` | `null` |

Comment basis: no parent is `[null, null]`; plain text is
`[PARENT, null]`; a link is `[PARENT, id]` with a positive integer `id` of at
most 12 digits. `PARENT` must be a candidate for that event and a plain
`PARENT` must be the fallback defined above. `HEAD` ends with `\n\n`, `TAIL`
begins `\n\n<br clear="all">\n\n---\n<sub>`, each at most 2048 bytes, neither
holding a protocol marker. A malformed basis is a malformed record. State
bounds in "Pending state" apply to the final render and basis together.

Choice is made once. The first dispatch persists the basis, including
no-link and plain text. A retry uses the stored basis from pending or the
receipt, never a later receipt, and never looks up a parent again.

The retry rendering uses the stored basis plus the new inputs. A changed
draft, actor, `--via` poster or displayed model changes the hash, so it is
`different input` and a refusal (and for pending, an abort before
reconciliation), never a repost. Reconcile and `resolve confirm|abandon` use
only the stored expected body, op, scope and basis; they never read agent
files, the current model, drafts or newer receipts.

### Legacy (pre-S7) state

Pre-S7 pending records and receipts hold old-format bodies and legacy basis
shapes (table above). They are valid evidence and are never rewritten,
reinterpreted, migrated or discarded; the task and record versions do not
change. The state reader accepts exactly the legacy shapes above, in both
pending and receipts (including abandoned), and nothing else. A legacy open
receipt is a creation receipt whose basis is `null`.

- Reconciliation, `resolve confirm|abandon` and close need no renderer and
  work exactly as at S6, from the stored expected bytes, op, scope and basis.
  They never read agent files or re-render. A legacy pending record still
  takes precedence over every other operation (S6); `prepare()` reconciles it
  before any refusal below, from stored expectations only.
- An invocation with the same operation and event as a legacy receipt or
  pending record is `different input`: refuse, with no write and no remote
  read. It never reports `already posted` and never dispatches.
- `update` and `tick` on a managed issue whose creation receipt is legacy
  (basis `null`) refuse with exactly this text, and nothing else:
  `issue body was created by an older version; update it by hand`. The
  refusal comes after pending precedence and local state validation, before
  any remote read, any draft or agent-file read, and any pending record.
  Zero writes are attempted and the state is byte-identical. `tick` with
  several steps refuses at the first step with no step processed.
- New-format comments on such a task are allowed and use S7 rules; close
  keeps S6 rules. New events create new S7 records beside the legacy ones.
  Historical pending records and receipts stay immutable: never rewritten,
  re-keyed, re-hashed, re-rendered or dropped, including after resolve.
- A new S7 record never carries a legacy shape: a missing or wrong-shaped
  basis on a new-format record is malformed.

### Privacy

Apply all S4 rules to each raw field independently, in this order. Do not
concatenate fields, substitute rendered text, or use raw fields only to
classify a final hit.

| Operation | Raw fields, in order |
| --- | --- |
| `open` | title, draft, speaking actor ID, speaking model value, CLI draft-selector event ID (not the fixed `create` event) |
| `comment` | draft, speaking actor ID, speaking model value, distinct poster ID and poster model value if present, CLI event ID |
| `update` | draft, CLI event ID |
| `tick` | current step ID, which is also the event ID |
| `close` | none; the mandatory denylist and all live gates still apply |

Title and draft are exactly the text as read, including CRLF and trailing
LFs. Each raw model value is everything after `model:` on the first
matching LF-delimited line, including leading and trailing spaces, tabs and
CR. A missing line supplies no raw value. Do not scan the rest of the
agent file or read a second file for a same-actor `--via`. Task and target
identifiers retain their existing structural and authority checks; any
occurrence in sent title or body is subject to final S4.

A raw hit stops at the first failing field and uses ordinary S4 output:
fixed rule names, line numbers relative to that field starting at 1,
and `nothing was posted; rewrite the text and try again` after rule hits.
Never echo the field value, term, path or matched text. An invalid model
with an S4 hit takes the raw diagnostic; if raw S4 passes, model grammar
still applies. Generated diagnostics do not override a raw refusal.

On the dispatch path under lock, use the current gate's denylist to check
the retained raw snapshots first, then check the complete outbound fields,
title then body where sent. This includes the header, full image URL,
anchor, footer, carried ticks and protocol markers. A preview is not the
final check. Do not remove or mask `github.com/<owner>/<repo>` before identity
matching, in raw or final checks. Keep S4's existing web-URL handling for
path matching: a benign URL is not an absolute path, but its content can
still match any applicable S4 rule.

After pending is persisted, run the final live gate. It reads the denylist
after live metadata and identity checks. If the denylist differs from the
one used for the complete locked checks, repeat the independent raw checks
in the same order and the complete final checks on the same snapshots, using
the new denylist. Do not reread drafts or actor files, rerender, change the
basis, or send different bytes. Missing or unreadable terms refuse as before.
Any known refusal here uses the rollback boundary below.

Generated bytes are the header, image URL (including owner, repository and
stem), anchor, footer and fixed template words. A denylist hit that lies in
or is caused only by generated bytes **fails the post**: zero attempted
writes, no new pending left behind on successful rollback, no retry, and
**no image fallback**: the script never drops the `<img>`, plain-texts the
parent or rewrites the render to avoid a hit. The diagnostic names the
field only, as the plan states ("validation errors name the field only"):
it carries no denylist term, no matched text, no URL, owner, repository,
stem or line number. Probe: `run/S7a-2/probe.log` shows terms `acme`,
`widgets`, `lead`, `assets`, `raw`, `head`, `model`, `unit` and `create` each
block the generated bytes.

Exact diagnostics (lead's wording). Message payload `M` is one of:

```
a denylist term matches the generated header (repository name); nothing was posted
a denylist term matches the generated footer; nothing was posted
```

The first applies when the hit lies in the image URL's owner or repository
segment; the second when it lies in the footer. If both apply, the header
message wins among generated-only denylist hits. Hits in user-authored text
or hits under other S4 rules, including local identity in the URL, use
ordinary S4 output. A term also found in a raw field already refuses at
the raw check. Hits in other generated bytes (heading, subline, stem,
anchor, markers, other template words) have no frozen payload; fixtures
must not assert one and the case is open for lead.

Stderr follows the existing `die` convention, read from `issue.py`:
`Refused(M)` is caught at the top level, which writes
`os.fsencode(f"issue.sh: {M}\n")` to stderr and exits with the refusal code
`1`. The exact stderr bytes are therefore `issue.sh: ` + `M` + one LF,
for example:

```
issue.sh: a denylist term matches the generated footer; nothing was posted\n
```

with no other stderr output and nothing on stdout. In particular there is no
`issue.sh: BLOCKED: ... (line N)` line, because that form comes from
`report_hits`, which names a rule and line numbers, and the two frozen
generated-only denylist messages must not call it. The exit code is `1`
(`3` is only for `closes-line`). There are zero attempted writes and the
task state is unchanged relative to the new intent's rollback boundary.

### Required fixtures (S7b)

Each runs offline against the isolated fake `gh`, with expected bytes from the
independence rules above, and asserts zero attempted writes where it refuses.

1. Left and right golden per side-table row, both judgment actors sharing one
   stem, an unmapped valid actor (no `<img>`, `<br clear>` kept), and a
   missing actor file (refuse, no avatar fallback).
2. Parents: confirmed link; reconciled-in-this-run link; earlier-enrollment,
   pending, abandoned and receipt-less parent as plain text; escalation
   fallback order; `decision-01`/near misses as left no-parent; late-parent
   retry keeps the first basis.
3. Anchor threshold: a 12-digit linked comment ID, with S4 passing on final
   bytes; a 13-digit comment ID rendered plain, post not refused, basis
   `[PARENT, null]`.
4. `--via` absent, same, distinct (poster model validated, not shown).
5. Model: shipped IDs, `synth-model-9`, `model not set`, hostile and
   malformed values refuse without echo, email-shaped model refused by S4.
6. Privacy: planted email in draft and in model; denylist term in draft,
   model, title; denylist term hitting only generated bytes (owner, repo,
   stem or template word) fails with zero writes and no image fallback;
   assert the exact stderr bytes for the two frozen diagnostics only.
   Recheck a denylist change after render; benign real-shaped URL and anchor
   pass.
7. Changed draft, actor, poster or model on retry is `different input`;
   `resolve confirm` after a model change uses the stored body.
8. Sequence open → tick → update → another tick → repeat update, with drafts
   containing `---`, blank lines and a heading-like first line.
9. Legacy state: a legacy confirmed comment, creation receipt and pending
   record (shapes in the basis table) load unchanged; **legacy pending
   reconciliation** via a different operation and via `resolve confirm` and
   `abandon` works from stored expectations and leaves the legacy bytes
   untouched; same-event retry is `different input`; `update` and `tick` on a
   legacy creation refuse with the exact older-version text and zero writes
   and a byte-identical state; a new-format comment on that task succeeds;
   close behaves as at S6.

R1 additions: independently block a raw-only speaking model term with
trailing whitespace, an email in a distinct poster's undisplayed model,
and a term in the `open` draft selector that does not occur in the final
render. Block a local-identity match in the image owner; keep a benign
real-shaped URL control. Assert zero attempted writes on each refusal.
Inject a generated-only footer term on the last `user` lookup, after
pending persistence, and assert the exact footer stderr above, zero
attempted writes, and restoration of the prior task bytes or absence.
For a fresh open, correct the denylist and require the first explicit
post to succeed without abandoning anything. Cover both prior record
and prior absence, and retain the S6 uncertain-dispatch controls.

R1 checklist and envelope fixtures:

- Tick a target ID that occurs twice in the checklist, including a case
  with one checked row. Require refusal, unchanged task and remote body,
  and zero attempted writes. For a unique target, repeat the same step in
  one invocation and again later; require only one PATCH for that event.
- Open, tick, then try an update omitting the confirmed ID. Require refusal,
  byte-identical task state (including receipts and basis), unchanged
  remote body and zero attempted writes. Also refuse if the replacement
  draft contains that confirmed ID twice. Restore one row for the ID and
  retry the refused update event; require success with the carried check
  and the original tick receipt. Repeat the tick; require no PATCH and the
  check still present. Retain the later-tick/repeated-update basis control
  in fixture 8.
- With no pending intent, separately corrupt the stored creation `HEAD`
  and `TAIL` while keeping each basis shape valid and leaving the last
  confirmed body intact. For each corruption run both `update` and `tick`;
  require refusal, byte-identical task state and zero `gh` invocations of
  any kind. Observe all invocations, not just numeric issue reads or
  mutation attempts. Keep a pending-precedence control: a different pending
  event still reconciles from stored expectations before the local envelope
  refusal of a new edit; no remote call is made for that new edit.

R1 active-target fixtures:

- Open, close, then repeat `open` with identical inputs and try `update`
  and `tick`. Each must read the exact bound issue and refuse on its closed
  state, without an active URL, new intent or attempted write. Cover both
  new edit events and confirmed edit repeats. Repeat `close` with the same
  reason: success with no additional PATCH. A changed close reason refuses.
- Revoke the task and explicitly enroll another issue as comment-only in
  the same approval generation. Repeat `open` with its original inputs.
  Require refusal before any `gh` call, no URL or attempted write, and
  byte-identical enrollment and receipt history.
- Keep a successful identical repeat `open` against its exact live open
  target, including after a confirmed edit. Refuse replaced IDs, wrong
  author, missing or repeated creation line, pull request and failed lookup.
  Migrate successful repeat-open fixtures (including same-event restart
  and concurrent open) to expect the added direct lookup, not another POST.
  Keep changed-pending-input controls at zero `gh` calls and retain the
  required reconciliation reads before a different command's own checks.

### Not verified offline

GitHub's treatment of `align` on `<img>`, `<br clear="all">` clearing,
anchor navigation, `raw/HEAD` default-branch resolution and private-repository
image access are unverified. Readable text must not depend on the image
loading. Checklist A5.4 is **unchecked**, user-only, separately authorized and
merge-blocking, and no check here may use the network or a real post. A
failed alignment needs a new decision, not a fallback.

## Lookup contract

Always gate on current origin, approved numeric repository, explicit host,
login and live metadata. `R` below is the verified numeric repository ID and
`N` is the exact issue number. `P` starts at 1. The following are argv
templates; each quoted endpoint is one argument with no literal quotes:

```
gh api --hostname github.com "repositories/R/issues/N"
gh api --hostname github.com --include "repositories/R/issues?state=all&sort=created&direction=asc&per_page=100&page=P"
gh api --hostname github.com --include "repositories/R/issues/N/comments?per_page=100&page=P"
```

The direct lookup returns one issue JSON object. For a page, stdout is one
HTTP status line and header block followed by a blank line and one UTF-8 JSON
array. Fixtures use `HTTP/2.0 200 OK`, LF header lines, a blank LF line and the
array; accept CRLF header lines too. Successful exit, status 200, and valid
headers and body are required. Only absence of `rel="next"` in a complete,
valid response ends the list. For example, a first issue-list page can include:

```
Link: <https://api.github.com/repositories/123/issues?state=all&sort=created&direction=asc&per_page=100&page=2>; rel="next"
```

A `next` link must identify `https://api.github.com` and the same
numeric route and query fields with `page=P+1`; compare query keys and values
without regard to order. Issue the next canonical argv, not the response URL.
Do not stop at the first match or infer completion from array length. A
malformed or conflicting link, wrong host/route/query, repeated ID or issue
number across pages, malformed item, more than 100 entries per page, failed or
over-cap response, timeout, or a continuation after page 50 is incomplete.
Retain pending even if an earlier page had an exact match.

An issue has `id`, `number`, `user.login`, string `title`, nullable string
`body`, and `state` (`open` or `closed`). Treat absent `state_reason` as null
for a read; the reason may also be `reopened`, `completed` or `not_planned`.
Managed comparisons require string `body`; null never equals an empty string.
Close proof requires the exact expected non-null reason. Reject a pull request
on direct lookup. In the repository issue list, skip valid pull-request entries; a
pull request with the pending marker is a conflict, never a match. A comment
has `id`, `user.login` and string `body`. If an issue or comment URL is shown,
derive it from the verified repository name, issue number and comment ID;
never trust `html_url` as identity. Extra response fields do not confer
authority. Reject malformed, ambiguous or lossy JSON for compared fields.

## Pending state and receipts

Use the stable checkout lock before the stable task lock. Hold the checkout
lock shared for task operations and exclusive for consent changes and terminal
resolution. Hold the task lock exclusive through lookup, dispatch and final
persistence. Re-gate after waits, after reconciliation, and immediately before
each write. Keep descriptor-relative no-follow access for state, locks and
atomic replacements. Revoke waits for writes; it needs neither network nor
denylist. Persist by same-directory temporary write, file fsync, atomic
replacement and directory fsync. Keep the lock inode separate from state.

The versioned task record distinguishes unbound creation intent, a managed
binding, a comment-only binding and a revoked binding. Reject malformed or
copied records before using them. Pending is null or a single tagged record
with `operation` as its tag, `scope` as specified above, string `event`,
64-digit lowercase hex `op_id` and `payload_sha`, and an `expected` object.
The scope supplies the bound target; `expected` has the fields below:

| Variant | Target and expected result |
| --- | --- |
| `open` | `author`, `title`, `body` with creation marker, `state=open`. No issue ID or grant yet. |
| `comment` | `author`, `body` with event marker. Comment ID is not known yet. |
| `update` / `tick` | `author`, `title`, `body` with original creation marker and new event marker, `state=open` for new intents, unchanged `state_reason`. |
| `close` | `author`, `title`, unchanged `body` with creation marker, `state=closed`, exact API `state_reason`. |

Reconcile older edit intents against their stored expectations, not a
rewritten `state`.

Persist pending and the expected result before attempting the write once.
Persist enough to compare exact bytes without re-reading drafts. Reject any
event whose pending or final record cannot fit readable state bounds before
dispatch. The existing separate state read cap is 256 KiB and write cap is
128 KiB. Failure to persist a result after dispatch leaves the attempt
ambiguous; do not report success.

For each new intent, retain the exact persisted task-file bytes, or confirmed
absence, immediately before replacing that state with pending. This boundary
is after any completed reconciliation or earlier tick in the same command,
not at command entry. A synthesized unbound record for a fresh `open` is not
prior state. Prepare for exact restoration within the existing safety and
state bounds before writing pending.

If the final gate or changed-denylist checks refuse while the command knows
it has not handed the mutation request to the transport, restore that snapshot
under the same checkout and task locks before reporting the original refusal.
Restore an existing record byte-for-byte through durable atomic replacement
using the pre-staged rollback temporary in "Private file paths".
If it was absent, remove only the newly created task file through its
directory descriptor and fsync the directory. Keep lock inodes and other
state intact. Do not merely clear pending or create a receipt,
tombstone or abandoned event. Never dispatch if rollback fails; report a
sanitized local state failure and do not claim restoration.

Do not roll back once the mutation request is handed to the transport, or
otherwise could have run. A timeout, transport failure, malformed response
or interruption is not proof of no attempt. Keep pending for uncertain
dispatch and use S6 reconciliation and terminal resolution. A restarted
process must not infer that a persisted intent never dispatched, even if the
previous process actually stopped before the request. There is no automatic
retry. Successful pre-dispatch rollback leaves the event unused and permits
a later, explicitly invoked and independently gated write.

A receipt has `status=confirmed` or `status=abandoned`, and the original
scope, operation, event, `op_id`, `payload_sha`, and any verified object IDs.
Include the confirmed issue number and issue ID for creation, and the comment
ID for comment confirmation. Never assign IDs from inconclusive evidence.
Persist it atomically with pending removal and any last-confirmed snapshot
change. Retain an unbound creation receipt under its original scope even
after binding the exact confirmed issue. Check input against an existing event
before reporting `already posted`: changed input is a refusal, not a success.
For a repeated update use the stored basis (original envelope and confirmed
tick set, see "Basis and repeatability"), not newer ticks. For a repeated tick there is no new body
argument; use the original step and scope, not a regenerated later body.
An abandoned event never reports success and never dispatches again.

### Active managed targets

After the usual S7 input checks and under the checkout and task locks, a
repeated `open` follows this order:

1. Validate local state and handle pending precedence as specified below.
   Changed input for the pending event refuses before any `gh` call.
   Reconciliation uses stored expectations; a completed reconciliation is
   not a substitute for the requested operation's checks.
2. Require a current managed binding for this checkout, host, approved
   repository ID, login, approval generation and task. Use only the confirmed
   `open`/`create` receipt identified by the binding's creation `op_id`.
   Its original scope must equal the current binding's unbound projection
   (the same checkout, host, repository, login, generation and task, with
   `binding_kind=unbound` and empty issue fields). Its confirmed issue
   number and object ID must equal the current binding's pair. Refuse
   revoked, old-generation or comment-only bindings, mismatches, and
   missing or abandoned creation proof before the repeat's live gate.
   Never fall back to historical receipts or treat such a refusal as a
   fresh create.
3. Compare the invocation against the receipt using S7's stored-basis
   input rules, including the legacy no-read refusal. Only then run the
   current live gate for the repeat and read the bound issue directly.
4. Return the verified issue URL only if that read proves the exact open
   target. This is a read-only success, not a new creation or an authority
   change. Pending open reconciliation still needs its complete listing;
   use the direct read after it, not the listing alone.

Exact open target means a valid direct numeric lookup on the verified
repository, not a pull request, with the bound issue number and object ID,
the original author, a string body containing the exact creation marker
line once, and `state=open`. Use the original creation line, not the
latest edit marker. A repeat `open` need not match the original title or
full creation body: confirmed edits may have changed the description.
For `update` and `tick`, this proof does not replace local envelope
validation or the full last-confirmed body comparison before a new edit.
An exact same-event edit reconciliation may supply the direct proof if it
proved the target open under the current gate. Keep its stored proof rules
unchanged and re-gate as required after reconciliation.

Failed scope, input, gate or target checks do not report active success,
persist a new intent, or attempt a write. Do not undo an earlier completed
reconciliation. A closed result is not permission to reopen, recreate or
rebind the issue. An old receipt cannot restore authority.

Do not apply the open-state requirement to `close`. Keep its S6 managed
target and input checks: a same-reason confirmed close on the exact
closed target succeeds without a second PATCH; a changed reason is
different input. Pending close confirmation still requires the exact
stored `closed` result and reason, with no replay. Comments and terminal
resolution are unchanged.

## Reconciliation and terminal resolution

Pending takes precedence over another task operation, including receipt
short-circuits, enrollment and `closes-line`. Resolve from stored intent, not
the new invocation. Abort a same-event invocation with changed input even if
its old intent can be confirmed. If a different operation proceeds after
exact reconciliation, it needs its own live gate and intent. Never dispatch
the pending request again, even after a crash before the child first ran.

Match actual values, not a claimed digest. For open or comment, require a
complete listing with exactly one object bearing the pending `op_id`, and
exact author, marker and final text for that object. Wrong content, wrong
author, repeated marker or more than one candidate is a conflict, not an
absent match. Check the bound issue before comment reconciliation. For
update/tick and close, require the exact direct-lookup object and compare
every applicable field in the pending table. Treat CRLF, terminal LF,
whitespace and Unicode differences as differences in remote text; do not
trim, normalize or ignore apparently valid human ticks. Before editing,
compare against the entire last confirmed body, including previous ticks and
markers. A response to dispatch can confirm only if it has the single exact
expected result with valid IDs and scope. For ambiguous dispatch, use the
complete lookup contract. No result, stale state, wrong close reason,
conflicting content or failed lookup keeps pending. Redact raw `gh` output
and report a fixed ambiguity diagnostic. A human can edit the issue between
the last read and the write; local locks do not prevent that race.

`issue.sh resolve <task> confirm|abandon` is a user-terminal command. Require
TTY on stdin and stdout and refuse any `OPENCODE*` environment variable,
including an empty one, before state or remote access. Agent permissions
must deny resolve through the wrapper, direct core invocation, and
read-prefixed command chains. A permission denial is a stop, not a reason to
try a different spelling or route. TTY checks and permissions are guardrails;
they do not authenticate the author of local files.

`confirm` uses the same complete exact lookup. If consent is still active,
record the confirmed result, and grant managed rights only for a confirmed
creation. A revoked or old-generation record can be confirmed only as
historical evidence, under current approval for the same repository and login.
Never restore an old grant or attach that issue to a new binding. `abandon`
is local only: preserve the original intent and prior issue identities in a
terminal receipt, remove its blocking pending state, and do not infer that
the remote write did or did not happen. It confers no authority. Only an
already authorized active binding can post a later, new event. Neither action
automatically rebinds a task, reopens an issue, or reuses an abandoned
creation, step or close event. Any later enrollment must be explicit and
comment-only. Revocation preserves unresolved evidence and its original
scope; new approval alone cannot reconcile or dispatch it.

Fixture checks must distinguish attempted and applied writes and observe the
required reads through completion. Incomplete lookup and terminal refusals
must never add a mutation attempt. Verify interruptions and concurrent cases
in isolated subprocesses; do not change the runner's process-wide state.
