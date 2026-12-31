# Offline issue-tracking tests

Run from the staged checkout. Each launch requires a new scratch directory
under `../run/` with an existing parent. The launcher uses the approved R0
cache seed at `../run/R0/cache/uv` and the R0 tools already installed on the
host. It does not install anything or use real `gh`.

```sh
bash -n tests/issue-tracking/isolate.sh
bash tests/issue-tracking/isolate.sh ../run/S1b-suite -- python3 tests/issue-tracking/run.py --case 'baseline/*.json'
bash tests/issue-tracking/isolate.sh ../run/S1-probe -- gh unknown
```

The probe must exit 97. The suite requires at least one matching case and
writes `report.txt`. All launches write `isolate.log` and keep their isolated
state. Use a fresh scratch name on every invocation.

The launcher clears the inherited environment, proves user, mount and network
isolation, checks failed TCP and DNS probes inside the namespace, and proves
tmpfs works before running any check. It copies the R0 seed to a writable
scratch cache, checks that `uv cache dir` points there, and probes cache and
temp writes. It hashes the original home cache listing before and after the
launch without reading file contents. Python means system Python except for
`uvx --offline ruff` and `uvx --offline bandit`, which use R0's exact CPython
3.13.12 interpreter. The launcher exits 2 on preflight failure without running
the command. It never falls back to an unisolated run.

Use the same launcher for the full suite, install, vendor and manual probes:

```sh
bash tests/issue-tracking/isolate.sh ../run/A1-suite -- python3 tests/issue-tracking/run.py
bash tests/issue-tracking/isolate.sh ../run/A1-ruff -- uvx --offline ruff check --select S,B,E,F,PL kit/skills/issue-tracking/scripts tests/issue-tracking
bash tests/issue-tracking/isolate.sh ../run/A1-bandit -- uvx --offline bandit -q -r kit/skills/issue-tracking/scripts
bash tests/issue-tracking/isolate.sh ../run/I1-install -- bash tests/issue-tracking/install_check.sh
bash tests/issue-tracking/isolate.sh ../run/V1-vendor -- python3 tests/issue-tracking/vendor_offline.py
bash tests/issue-tracking/isolate.sh ../run/A5-manual -- bash -c 'git --version; command -v gh'
```

Use `$ISSUE_TEST_ROOT` for disposable writes in a launched command. The manual
example only shows the offline launch procedure; it does not satisfy the live
merge gates. There is no filesystem sandbox: run only trusted test code and
keep writes in scratch.

## Case format

One UTF-8 JSON object per `cases/<area>/<name>.json`. Use synthetic values
only. Omit optional fields unless the case needs them.

| Field | Shape and meaning |
| --- | --- |
| `setup` | Optional object describing a new Git checkout. Keys below. |
| `commands` | Nonempty array. Each entry is one command or a `{"parallel": [command, command]}` pair. Groups run in sequence; each pair starts both child commands and waits for both. |
| `fake` | Optional object with `routes`, `remote` and `drift`. Keys below. |
| `expect` | Required object with `commands`, `attempted`, `applied` and `absent` arrays. |
| `red` | Nonempty string for feature cases: reason the pre-step run must fail. |

### Checkout and commands

- `setup.origin`: origin URL; defaults to `https://github.com/demo/widget`.
- `setup.files`: map from checkout-relative path to literal UTF-8 text or an
  object `{"hex": "..."}` for arbitrary bytes. No newline is added.
- `setup.directories` and `setup.fifos`: arrays of checkout-relative paths.
  `setup.symlinks`: map from link path to target path, both checkout-relative.
  No absolute paths, parent traversal or `.git` segments.
- A command has `argv`, with `issue`, `git` or `python3` as its first item.
  `issue` runs the checkout's entry point through Bash; the other two use the
  system executables. A complete `{issue}` argument in a Git or Python command
  expands to the selected entrypoint path. Run a fixture-owned Python driver
  for deterministic interception or setup that needs the live checkout.
- Optional `stdin` is exact UTF-8 text; default empty. `tty: true` gives the
  command a pseudo-terminal on stdin and stdout, without echoing input.
  Include a newline for line-based input. PTY output can have CRLF.
- Optional `env` maps `GH_*`, `GITHUB_*` or `OPENCODE*` names to synthetic
  string values or `null` to unset them. An empty string stays set. Do not
  put credentials in a fixture. `GH_CONFIG_DIR` is unset unless a case sets it.

### Strict fake `gh`

- `fake.routes`: exact argv allowlist, excluding `gh` itself. Each route
  has `argv` and a nonempty `replies` array. No wildcards, flag reordering
  or fallback. One reply is consumed per exact call; `repeat: true` makes
  the last reply reusable. Unlisted or exhausted calls are logged and exit
  97. An unexpected call fails the suite even when the script swallows it.
- For writes, set route `mutation` to `{"verb": "...", "target": "..."}`.
  This labels the attempt. The fake adds the actual `argv` and `stdin_hex`
  to that record. A title or reason in argv thus participates in exact
  comparison; stdin includes every byte, including trailing newlines.
- A reply may set `stdout` and `stderr` (literal text), `exit` (default 0),
  `kill: true` (SIGKILL after persistence), `apply: false` (log a mutation
  attempt without applying it), and `set` (replace named top-level keys in
  remote state). By default matched mutation replies apply even when they
  fail or are killed. Define raw malformed output or listing errors with
  literal replies. Distinct page argv or repeated replies model late pages.
- `fake.remote`: initial JSON object. Use `stdout_from: "key"` instead of
  literal stdout to return the updated value of that remote key as JSON
  with a newline. Seed and update metadata, issues, and comments with this
  object and reply `set` patches; the fake does not infer GitHub behavior.
- `fake.drift`: map from 1-based call number (a JSON string key) to a patch
  of remote keys. A patch takes effect after that call's reply is selected.
  Use it to change visibility, login, ID or repository name before a later
  call. Calls and mutations are totally ordered by a lock, and JSON state
  persists across processes.

### Expectations and red runs

- `expect.commands`: in execution order, or declaration order within each
  parallel pair. Each object requires `exit`. Optional `stdout` and `stderr`
  compare exact UTF-8 bytes; `stdout_contains` and `stderr_contains` are
  arrays of required UTF-8 substrings.
- `expect.attempted` and `expect.applied`: ordered arrays of complete
  `{"verb": "...", "target": "...", "argv": [...], "stdin_hex": "..."}`
  records. Use `[]` when no write should have been attempted or applied.
- `expect.absent`: array of UTF-8 sentinels forbidden in every command's
  stdout/stderr and every recorded fake-gh argv. Do not use real secrets.

### Baseline setup

Use a fictional actor file `.opencode/agents/<actor>.md` for open or comment.
For update, tick and comment, return the required body or comment listing
from the exact legacy `gh` argv in `issue.sh`. Open and comment build a marker
inside a `--jq` argument; include it literally in the route. Copy expected
argv order and derive expected payload bytes independently from the behavior.
Blocked path and email cases require empty attempted/applied arrays.

Select feature cases with repeatable `--case` globs. For a pre-step check,
pass `--script` pointing at the saved `issue.sh` and add `--red`. A red case
passes only if its green expectations fail and the recorded `red` string
appears in stdout, stderr or the harness's safe failure summary. Omit
`--red` for the post-step and full-suite runs.
