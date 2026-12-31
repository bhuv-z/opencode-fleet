#!/usr/bin/env bash
# I1 install check (batch 7): offline checks for install.py against the staged kit.
#
# Launch from the clone root through the S1 isolation launcher (fake gh only,
# no network):
#   bash tests/issue-tracking/isolate.sh ../run/I1-1/combined -- \
#     bash tests/issue-tracking/install_check.sh
#
# The staged kit is materialized from the Git index (not the worktree) onto the
# namespace tmpfs, so index modes and file modes are real (plan risk
# "/mnt/c file modes"; Round 2 decision 8). Projects are disposable siblings of
# the staged kit. All writes stay under $ISSUE_TEST_ROOT; the clone is used
# read-only (index queries only). Expected values are transcribed from
# kit/skills/issue-tracking/scripts/issue.py, tests/issue-tracking/PROTOCOL.md
# and kit/opencode.jsonc; they are never derived from installer output.
#
# Contract: .opencode/plan/issue-tracking.md step I1, Round 2 decisions 8-9,
# persona decision 7 (12 PNG paths and bytes on fresh and upgrade; both
# judgment IDs select the shared file).
#
# R1 setup migration (frozen tests/issue-tracking/PROTOCOL.md, "Setup, private
# destinations and terminal enrollment (R1)" / "Private file paths"): the
# ignore probes extend from the three legacy paths to the protocol's actual
# destination table, --no-gitignore gains missing-rules and valid-user-rules
# coverage, and the installed gate is checked on destinations outside the
# legacy three. Changed check semantics: absent-probes-ignored and
# overridden-probes-not-ignored now cover the full destination table.
# Expected old-runtime behavior: the staged issue.py require_private checks
# only the three legacy probes, so under legacy-only rules it passes the gate
# and reaches the offline fetch; gate-destinations-refuses is the expected
# migration red until the R1 runtime fix lands. The staged tracked refusal
# already prints the frozen message "a private local path is tracked by Git
# or Git cannot be read", which the existing substring checks still match.
# Staging note: the runner invokes this script from the worktree and the
# script reads the Git index only to materialize the staged kit, so staging
# this script changes no check outcome; the migration red turns green only
# when the fixed runtime is staged (checkout-index materializes it).

set -uo pipefail

# isolate.sh runs with umask 077; the staged kit must carry the git index modes
# (755/644), so restore the conventional umask for this process only.
umask 022

ROOT=${ISSUE_TEST_ROOT:?ISSUE_TEST_ROOT not set; launch via tests/issue-tracking/isolate.sh}
CLONE=$PWD
TMPFS=$ROOT/tmpfs
STAGE=$TMPFS/kit

PASS_N=0
FAIL_N=0
printf 'check\tresult\tdetail\n' > "$ROOT/checks.tsv"

die() { printf 'FATAL: %s\n' "$*" >&2; exit 2; }

section() { printf '\n## %s\n' "$1"; }

record() { # <pass|fail> <name> <detail>
    if [[ $1 = pass ]]; then PASS_N=$((PASS_N + 1)); else FAIL_N=$((FAIL_N + 1)); fi
    printf '%s\t%s\t%s\n' "$2" "$1" "$3" >> "$ROOT/checks.tsv"
    printf '%s %s -- %s\n' "$1" "$2" "$3"
}
ok() { record pass "$1" "${2:-}"; }
bad() { record fail "$1" "${2:-}"; }

# check-ignore exit status: 0 = ignored, 1 = not ignored, other = error.
ci() { # <project> <noindex|default> <path> -> prints rc
    local rc=0
    if [[ $2 = noindex ]]; then
        git -C "$1" check-ignore -q --no-index -- "$3" || rc=$?
    else
        git -C "$1" check-ignore -q -- "$3" || rc=$?
    fi
    printf '%s' "$rc"
}

INSTALL_RC=0
INSTALL_OUT=""
install_run() { # <project-dir> [install.py flags...]
    INSTALL_OUT=$(python3 "$STAGE/install.py" "$@" 2>&1)
    INSTALL_RC=$?
}

PTY_RC=0
PTY_OUT=""
run_pty() { # <cwd> <bash -c script>
    PTY_OUT=$(python3 "$ROOT/py/ptyrun.py" "$1" "$2" 2>&1)
    PTY_RC=$?
}

# Sensitive paths. Decision 9: the ignore and index checks run on these actual
# paths before drafts, denylist or state exist. The R1 migration replaces the
# three legacy probes (approval, denylist, draft title) with the frozen
# protocol's actual destination table. The concrete task, event and nonce
# values stand in for the protocol's <task>, <event> and <nonce> placeholders;
# the probe files never need to exist for the ignore checks.
DEST_TITLE=".opencode/plan/demo.issue/title.txt"
DEST_EVENT=".opencode/plan/demo.issue/step-S2.md"
DEST_DENYLIST=".opencode/issue-denylist.txt"
DEST_APPROVAL=".opencode/issue-tracking/approval.json"
DEST_TASK_STATE=".opencode/issue-tracking/tasks/demo.json"
DEST_CHECKOUT_LOCK=".opencode/issue-tracking/locks/checkout.lock"
DEST_TASK_LOCK=".opencode/issue-tracking/locks/task-demo.lock"
DEST_APPROVAL_TMP=".opencode/issue-tracking/.approval.json.0123456789abcdef.tmp"
DEST_TASK_TMP=".opencode/issue-tracking/tasks/.demo.json.0123456789abcdef.tmp"
DESTINATIONS=(
    "$DEST_TITLE" "$DEST_EVENT" "$DEST_DENYLIST" "$DEST_APPROVAL"
    "$DEST_TASK_STATE" "$DEST_CHECKOUT_LOCK" "$DEST_TASK_LOCK"
    "$DEST_APPROVAL_TMP" "$DEST_TASK_TMP"
)
LISTED_STATE=".opencode/issue-tracking"
LISTED_DRAFT=".opencode/plan"

# The exact gitignore block install.py writes, transcribed from install.py
# (GITIGNORE_BLOCK).
GITIGNORE_EXPECTED='# fleet:begin (opencode-fleet: track the kit, ignore plans and caches)
.opencode/*
!.opencode/agents/
!.opencode/skills/
!.opencode/opencode.jsonc
!.opencode/opencode.project.jsonc
!.opencode/fleet.lock
# fleet:end
'

# ---------------------------------------------------------------- environment
section "environment"
[[ -d $TMPFS ]] || die "no tmpfs at $TMPFS"
[[ $(stat -f -c %T "$TMPFS") = tmpfs ]] || die "$TMPFS is not tmpfs"
ok env-tmpfs "$TMPFS is tmpfs"
[[ -d $CLONE/.git ]] || die "launch from the clone root; \$PWD is not the clone"
ok env-clone "running from the clone root"
[[ $(command -v gh) = "$ROOT/bin/gh" ]] || die "gh is not the fake gh"
ok env-fake-gh "gh is the isolated fake"
for tool in git python3 sha256sum cmp find stat sort; do
    command -v "$tool" >/dev/null || die "missing tool: $tool"
done
ok env-tools "required tools present"

INDEX_BEFORE=$(sha256sum "$CLONE/.git/index" | cut -d' ' -f1) || die "cannot hash the clone index"

# One private snapshot of the index, copied once; every index read below uses
# it (GIT_INDEX_FILE), so concurrent staging cannot change what is checked
# mid-run. The clone itself is only ever read.
SNAP=$ROOT/index-snapshot
cp "$CLONE/.git/index" "$SNAP" || die "cannot copy the clone index"
ok index-snapshot "the clone index was copied once for consistent reads"

# ------------------------------------------------------- python helper drivers
mkdir -p "$ROOT/py"

# Runs a command in a new pty session (issue.sh approve needs a terminal for
# require_terminal), merges stderr into stdout and exits with the child code.
cat > "$ROOT/py/ptyrun.py" <<'PY'
import os
import pty
import sys

cwd, script = sys.argv[1], sys.argv[2]
pid, fd = pty.fork()
if pid == 0:
    try:
        os.chdir(cwd)
        os.execvp("bash", ["bash", "-c", script])
    except OSError:
        os._exit(127)
out = bytearray()
while True:
    try:
        data = os.read(fd, 65536)
    except OSError:
        break
    if not data:
        break
    out.extend(data)
_, status = os.waitpid(pid, 0)
sys.stdout.buffer.write(bytes(out))
sys.stdout.buffer.flush()
if os.WIFEXITED(status):
    sys.exit(os.WEXITSTATUS(status))
os._exit(128 + (os.WTERMSIG(status) if os.WIFSIGNALED(status) else 0))
PY

# Verifies the staged tree equals the git index: same paths, same content and
# same executable bit, nothing extra. Content is compared with git's own
# object hashing in one call: this host's git uses truncated-SHA-256 object
# hashes (the empty blob hashes to 473a0f4c..., not the standard e69de29b...),
# so a standard sha1 recomputation would false-fail here.
cat > "$ROOT/py/fidelity.py" <<'PY'
import os
import stat
import subprocess
import sys

stage = sys.argv[1]
out = subprocess.run(
    ["git", "ls-files", "-s", "-z"], capture_output=True, check=True,
    env={**os.environ, "GIT_INDEX_FILE": sys.argv[2]},
).stdout
entries = {}
for rec in out.split(b"\0"):
    if not rec:
        continue
    meta, path = rec.split(b"\t", 1)
    mode, sha, _stage = meta.split()
    entries[path.decode("utf-8")] = (mode.decode(), sha.decode())

rel_paths = []
for root, _dirs, files in os.walk(stage):
    for name in files:
        full = os.path.join(root, name)
        rel = os.path.relpath(full, stage).replace(os.sep, "/")
        rel_paths.append((rel, full))
if any("\n" in rel for rel, _full in rel_paths):
    sys.exit("newline in a staged path")
proc = subprocess.run(
    ["git", "hash-object", "--stdin-paths"],
    input=("\n".join(full for _rel, full in rel_paths) + "\n").encode("utf-8"),
    capture_output=True, check=True,
)
hashes = proc.stdout.decode("utf-8").splitlines()
if len(hashes) != len(rel_paths):
    sys.exit(f"hash count mismatch: {len(hashes)} vs {len(rel_paths)}")

seen = set()
errors = []
for (rel, full), sha in zip(rel_paths, hashes):
    seen.add(rel)
    if rel not in entries:
        errors.append(f"extra file not in index: {rel}")
        continue
    mode, want = entries[rel]
    if sha != want:
        errors.append(f"content differs from index: {rel}")
    st = os.stat(full)
    if (mode == "100755") != bool(stat.S_IMODE(st.st_mode) & 0o111):
        errors.append(f"mode differs from index: {rel}")
for rel in sorted(entries):
    if rel not in seen:
        errors.append(f"missing from stage: {rel}")
if errors:
    print("; ".join(errors[:10]))
    sys.exit(1)
print(f"fidelity-ok {len(entries)} files")
PY

# Compares the installed issue.py ASSETS map against the PROTOCOL.md asset map:
# 13 actors onto 12 files, both judgment IDs sharing builder-judgment.
cat > "$ROOT/py/assets.py" <<'PY'
import ast
import sys

EXPECTED = {
    "arbiter": "arbiter", "builder": "builder", "builder-bulk": "builder-bulk",
    "builder-judgment-claude": "builder-judgment",
    "builder-judgment-gpt": "builder-judgment",
    "coordinator": "coordinator", "critic": "critic", "lead": "lead",
    "runner": "runner", "runner-fast": "runner-fast", "scout": "scout",
    "scribe": "scribe", "visual": "visual",
}
# Transcribed from tests/issue-tracking/PROTOCOL.md "Asset map": exactly these
# 13 actors map to these 12 files; both judgment IDs share one file; planner
# is not shipped.
tree = ast.parse(open(sys.argv[1], encoding="utf-8").read())
found = None
for node in ast.walk(tree):
    if isinstance(node, ast.Assign):
        for target in node.targets:
            if getattr(target, "id", None) == "ASSETS":
                found = ast.literal_eval(node.value)
if found is None:
    sys.exit("no ASSETS assignment found")
if found != EXPECTED:
    sys.exit(f"ASSETS mismatch: {found!r}")
if len(set(EXPECTED.values())) != 12:
    sys.exit("expected 12 distinct stems")
print("assets-ok")
PY

# Checks the installed opencode.jsonc. mode=default: with no overlay the
# installed config must equal the kit config. mode=overlay: the overlay must
# override websearch and append its rule after the kit deny it overrides. Both
# modes: the new issue-tracking denies and the composite gh denies follow every
# read allow, so a chain that starts with a read cannot win by rule order.
cat > "$ROOT/py/config.py" <<'PY'
import json
import sys

READ_ALLOWS = ["gh issue view *", "gh issue list *", "gh pr view *",
               "gh pr list *", "gh pr diff *", "gh pr checks *"]
NEW_DENIES = ["*issue.sh approve*", "*issue.sh enroll*", "*issue.sh revoke*",
              "*issue.sh resolve*", "*issue.py*",
              ".opencode/issue-tracking/*", "*/.opencode/issue-tracking/*"]
# The composite denies follow the read allows, so a chain that starts with a
# read cannot win by rule order (kit/opencode.jsonc comment). The blanket
# "gh *" deny sits above the read allows on purpose: later rules win, so the
# read allows still apply; its position is not asserted, only its presence.
COMPOSITE_DENIES = ["* gh *", "*/gh *", "*(gh *", "*`gh *", "*'gh *",
                    '*"gh *', "*;gh *", "*&gh *", "*|gh *"]


def load(path):
    text = open(path, encoding="utf-8").read()
    kept = [line for line in text.splitlines()
            if not line.lstrip().startswith("//")]
    return json.loads("\n".join(kept))


mode, inst_path, kit_path = sys.argv[1], sys.argv[2], sys.argv[3]
inst, kit = load(inst_path), load(kit_path)
if mode == "default":
    if inst != kit:
        sys.exit("installed config differs from the kit config")
    if inst.get("websearch") is not False:
        sys.exit("websearch must stay false in the default install")
else:
    entry = {"action": "shell", "resource": "*issue.py*", "effect": "allow"}
    if inst.get("websearch") is not True:
        sys.exit("the overlay must override websearch to true")
    if inst.get("permissions") != kit["permissions"] + [entry]:
        sys.exit("overlay permissions must be appended after the kit rules")
    rules = inst["permissions"]
    hits = [i for i, rule in enumerate(rules)
            if rule.get("resource") == "*issue.py*"]
    if (len(hits) != 2 or hits[1] != len(rules) - 1
            or rules[hits[1]].get("effect") != "allow"):
        sys.exit("the overlay allow must come last, after the kit deny")
    if rules[hits[0]].get("effect") != "deny":
        sys.exit("the kit rule for *issue.py* must remain a deny")
resources = [rule.get("resource") for rule in inst["permissions"]]
for rule in READ_ALLOWS:
    if rule not in resources:
        sys.exit(f"read allow missing: {rule}")
if "gh *" not in resources:
    sys.exit("the blanket gh deny is missing")
last_read = max(resources.index(rule) for rule in READ_ALLOWS)
for rule in NEW_DENIES + COMPOSITE_DENIES:
    if rule not in resources:
        sys.exit(f"deny missing: {rule}")
    if resources.index(rule) <= last_read:
        sys.exit(f"deny not after the read allows: {rule}")
print("config-ok")
PY

# ------------------------------------------------------------ staged kit (index)
section "staged kit materialized from the git index"
mkdir -p "$STAGE"
if (cd "$STAGE" && GIT_INDEX_FILE="$SNAP" git --git-dir="$CLONE/.git" checkout-index -a); then
    ok stage-checkout-index "git checkout-index from the index snapshot succeeded"
else
    bad stage-checkout-index "git checkout-index failed"
fi
if FID=$(python3 "$ROOT/py/fidelity.py" "$STAGE" "$SNAP" 2>&1); then
    ok stage-index-fidelity "$FID"
else
    bad stage-index-fidelity "$FID"
fi
STAGE_MODE=$(stat -c %a "$STAGE/kit/skills/issue-tracking/scripts/issue.sh")
if [[ $STAGE_MODE = 755 ]]; then
    ok stage-issue-sh-mode-755 "staged copy is 755"
else
    bad stage-issue-sh-mode-755 "staged copy mode is $STAGE_MODE, want 755"
fi

# Index mode of the wrapper, checked separately from every installed mode.
INDEX_MODE=$(GIT_INDEX_FILE="$SNAP" git ls-files -s -- kit/skills/issue-tracking/scripts/issue.sh | cut -d' ' -f1)
if [[ $INDEX_MODE = 100755 ]]; then
    ok index-issue-sh-100755 "kit index mode is 100755"
else
    bad index-issue-sh-100755 "kit index mode is $INDEX_MODE, want 100755"
fi

# --------------------------------------------------------------------- dry run
section "dry run writes nothing"
PD=$TMPFS/proj-dry
mkdir -p "$PD"
install_run "$PD" --dry-run
if [[ $INSTALL_RC -eq 0 ]]; then ok dry-rc0 "exit 0"; else bad dry-rc0 "exit $INSTALL_RC: $INSTALL_OUT"; fi
if grep -q -- "would write" <<< "$INSTALL_OUT" && grep -q -- "would replace" <<< "$INSTALL_OUT"; then
    ok dry-would-lines "output lists would-write and would-replace actions"
else
    bad dry-would-lines "no would-write/would-replace lines in: $INSTALL_OUT"
fi
if grep -q -- "done (dry run)" <<< "$INSTALL_OUT"; then
    ok dry-done-line "output ends with the dry-run notice"
else
    bad dry-done-line "no dry-run notice in: $INSTALL_OUT"
fi
DRY_LEFT=$(find "$PD" -mindepth 1 | wc -l)
if [[ $DRY_LEFT -eq 0 ]]; then
    ok dry-project-untouched "the project is still empty"
else
    bad dry-project-untouched "$DRY_LEFT entries appeared in the project"
fi

# --------------------------------------------------------------- fresh install
section "fresh install"
PF=$TMPFS/proj-fresh
mkdir -p "$PF"
git -C "$PF" init -q
git -C "$PF" remote add origin https://github.com/demo/widget
install_run "$PF"
if [[ $INSTALL_RC -eq 0 ]]; then ok fresh-rc0 "exit 0"; else bad fresh-rc0 "exit $INSTALL_RC: $INSTALL_OUT"; fi
if grep -q -- "done: run" <<< "$INSTALL_OUT" && grep -q -- "NOTE: project-tools created from the template" <<< "$INSTALL_OUT"; then
    ok fresh-done-and-note "done notice and the project-tools template note"
else
    bad fresh-done-and-note "missing done/NOTE in: $INSTALL_OUT"
fi

OCP=$PF/.opencode
GIT_INDEX_FILE="$SNAP" git ls-files -- kit/agents/ | sed 's|^kit/agents/||' | sort > "$ROOT/agents-expected.txt"
find "$OCP/agents" -maxdepth 1 -type f -printf '%f\n' 2>/dev/null | sort > "$ROOT/agents-installed.txt"
if cmp -s "$ROOT/agents-expected.txt" "$ROOT/agents-installed.txt"; then
    ok fresh-agents-exact "$(wc -l < "$ROOT/agents-expected.txt") agents installed exactly"
else
    bad fresh-agents-exact "installed agents differ from the index"
fi

find "$STAGE/kit/skills" -mindepth 1 -maxdepth 1 -type d -printf '%f\n' | sort > "$ROOT/skills-kit.txt"
find "$OCP/skills" -mindepth 1 -maxdepth 1 -type d -printf '%f\n' 2>/dev/null | sort > "$ROOT/skills-installed.txt"
{ cat "$ROOT/skills-kit.txt"; echo project-tools; } | sort > "$ROOT/skills-expected.txt"
if cmp -s "$ROOT/skills-expected.txt" "$ROOT/skills-installed.txt"; then
    ok fresh-skills-exact "$(wc -l < "$ROOT/skills-expected.txt") skill directories installed exactly"
else
    bad fresh-skills-exact "installed skills differ from the kit plus project-tools"
fi

# The issue-tracking skill tree: every indexed path present with index bytes.
SKILL_FAIL=""
SKILL_COUNT=0
while read -r mode sha _stage path; do
    SKILL_COUNT=$((SKILL_COUNT + 1))
    rel=${path#kit/skills/issue-tracking/}
    installed="$OCP/skills/issue-tracking/$rel"
    if [[ ! -f $installed ]]; then
        SKILL_FAIL="$SKILL_FAIL missing:$rel"
        continue
    fi
    actual=$(git hash-object -- "$installed")
    [[ $actual = "$sha" ]] || SKILL_FAIL="$SKILL_FAIL differs:$rel"
done < <(GIT_INDEX_FILE="$SNAP" git ls-files -s -- kit/skills/issue-tracking/)
if [[ -z $SKILL_FAIL && $SKILL_COUNT -gt 0 ]]; then
    ok fresh-skill-tree-matches-index "$SKILL_COUNT skill files match the index bytes"
else
    bad fresh-skill-tree-matches-index "count=$SKILL_COUNT errors:${SKILL_FAIL:- none}"
fi

# All 12 PNG paths and bytes, checked against the index blobs (persona
# decision 7). Re-run after the upgrade below.
png_check() { # <label>
    local dir="$OCP/skills/issue-tracking/assets" fail="" count=0 name installed actual blob
    while read -r _mode blob _stage path; do
        name=${path##*/}
        count=$((count + 1))
        installed="$dir/$name"
        if [[ ! -f $installed ]]; then
            fail="$fail missing:$name"
            continue
        fi
        actual=$(git hash-object -- "$installed")
        [[ $actual = "$blob" ]] || fail="$fail differs:$name"
    done < <(GIT_INDEX_FILE="$SNAP" git ls-files -s -- kit/skills/issue-tracking/assets/)
    local files
    files=$(find "$dir" -type f | wc -l)
    [[ $count -eq 12 ]] || fail="$fail indexed-png-count=$count"
    [[ $files -eq 12 ]] || fail="$fail installed-file-count=$files"
    for stray in builder-judgment-claude.png builder-judgment-gpt.png planner.png runer-fast.png builder-judgement.png; do
        [[ ! -e $dir/$stray ]] || fail="$fail stray:$stray"
    done
    if [[ -z $fail ]]; then
        ok "$1" "12 PNG paths and bytes match the index; no strays"
    else
        bad "$1" "errors:${fail}"
    fi
}
png_check fresh-png-exact-12

# Shared judgment mapping, checked independently of the byte comparison.
if MAP=$(python3 "$ROOT/py/assets.py" "$OCP/skills/issue-tracking/scripts/issue.py" 2>&1); then
    ok fresh-judgment-map "$MAP; both judgment IDs select the shared builder-judgment.png"
else
    bad fresh-judgment-map "$MAP"
fi
if [[ -f "$OCP/agents/builder-judgment-claude.md" && -f "$OCP/agents/builder-judgment-gpt.md" ]]; then
    ok fresh-judgment-agents "both judgment agent files installed"
else
    bad fresh-judgment-agents "a judgment agent file is missing"
fi

# Installed wrapper mode, separate from the index and staged modes.
INST_MODE=$(stat -c %a "$OCP/skills/issue-tracking/scripts/issue.sh")
if [[ $INST_MODE = 755 && -x "$OCP/skills/issue-tracking/scripts/issue.sh" ]]; then
    ok fresh-installed-issue-sh-755 "installed wrapper is 755 and executable"
else
    bad fresh-installed-issue-sh-755 "installed wrapper mode is $INST_MODE, want 755"
fi

# Merged config with no overlay: equal to the kit config; denies after allows.
if head -n 1 "$OCP/opencode.jsonc" 2>/dev/null | grep -q '^// Generated by opencode-fleet install\.py'; then
    ok fresh-config-header "generated header comments present"
else
    bad fresh-config-header "generated header comments missing"
fi
if CFG=$(python3 "$ROOT/py/config.py" default "$OCP/opencode.jsonc" "$STAGE/kit/opencode.jsonc" 2>&1); then
    ok fresh-config-default "$CFG"
else
    bad fresh-config-default "$CFG"
fi

# AGENTS.md: exact fresh-install content around the kit core block.
{
    printf '# AGENTS.md\n\n'
    cat "$STAGE/kit/AGENTS.core.md"
    printf '\n## Project\n\n<!-- fleet-setup fills this in. -->\n'
} > "$ROOT/agents-md-expected.txt"
if cmp -s "$PF/AGENTS.md" "$ROOT/agents-md-expected.txt"; then
    ok fresh-agents-md "AGENTS.md matches the fresh-install template"
else
    bad fresh-agents-md "AGENTS.md differs from the expected fresh content"
fi

printf '%s' "$GITIGNORE_EXPECTED" > "$ROOT/gitignore-expected.txt"
if cmp -s "$PF/.gitignore" "$ROOT/gitignore-expected.txt"; then
    ok fresh-gitignore-block ".gitignore is exactly the fleet block"
else
    bad fresh-gitignore-block ".gitignore differs from the fleet block"
fi

if LOCK=$(python3 - "$OCP/fleet.lock" "$ROOT/agents-expected.txt" "$ROOT/skills-kit.txt" <<'PY' 2>&1
import json
import sys

lock = json.load(open(sys.argv[1], encoding="utf-8"))
agents = open(sys.argv[2], encoding="utf-8").read().split()
skills = open(sys.argv[3], encoding="utf-8").read().split()
for key in ("kit_commit", "agents", "skills"):
    if key not in lock:
        sys.exit(f"fleet.lock lacks {key}")
if lock["agents"] != sorted(agents):
    sys.exit("fleet.lock agents differ from the kit agents")
if lock["skills"] != sorted(skills):
    sys.exit("fleet.lock skills differ from the kit skills")
print(f"fleet.lock lists {len(agents)} agents and {len(skills)} skills")
PY
); then
    ok fresh-fleet-lock "$LOCK"
else
    bad fresh-fleet-lock "$LOCK"
fi

# ------------------------------------------- exclusions absent (decision 9)
section "exclusions absent: sensitive paths do not exist yet"
MISSING=""
for path in "$LISTED_STATE" "$LISTED_DRAFT" ".opencode/issue-denylist.txt"; do
    [[ ! -e "$PF/$path" ]] || MISSING="$MISSING exists:$path"
done
if [[ -z $MISSING ]]; then
    ok absent-sensitive-paths-missing "state, denylist and draft paths are absent"
else
    bad absent-sensitive-paths-missing "${MISSING# }"
fi
IGN_FAIL=""
for probe in "${DESTINATIONS[@]}"; do
    [[ $(ci "$PF" noindex "$probe") = 0 ]] || IGN_FAIL="$IGN_FAIL noindex:$probe"
    [[ $(ci "$PF" default "$probe") = 0 ]] || IGN_FAIL="$IGN_FAIL default:$probe"
done
if [[ -z $IGN_FAIL ]]; then
    ok absent-probes-ignored "git check-ignore covers the full R1 destination table"
else
    bad absent-probes-ignored "${IGN_FAIL# }"
fi
TRACKED=$(git -C "$PF" ls-files -- "$LISTED_STATE" "$LISTED_DRAFT" ".opencode/issue-denylist.txt")
if [[ -z $TRACKED ]]; then
    ok absent-paths-untracked "no sensitive path is tracked"
else
    bad absent-paths-untracked "tracked: $TRACKED"
fi

# ------------------------------------- gate passes on a clean project (real)
section "gate passes with the real wrapper (offline fake gh)"
WRAP="$OCP/skills/issue-tracking/scripts/issue.sh"
run_pty "$PF" "exec '$WRAP' approve 2>&1"
if [[ $PTY_RC -ne 0 ]] \
    && grep -q -- "cannot read from GitHub" <<< "$PTY_OUT" \
    && ! grep -q -- "tracked by Git" <<< "$PTY_OUT" \
    && ! grep -q -- "not ignored" <<< "$PTY_OUT"; then
    ok gate-clean-reaches-offline-fetch "require_private passed; the offline fake refused the fetch (exit $PTY_RC)"
else
    bad gate-clean-reaches-offline-fetch "exit $PTY_RC output: $PTY_OUT"
fi
if [[ ! -e "$PF/$LISTED_STATE" ]]; then
    ok gate-clean-wrote-nothing "no state directory appeared"
else
    bad gate-clean-wrote-nothing "the refused approve created state"
fi

# ------------------------------------------------------------------- upgrade
section "upgrade: installing twice is idempotent, drift is repaired"
TREE_BEFORE=$(find "$PF" -path "$PF/.git" -prune -o -type f -exec sha256sum {} + | sort)
install_run "$PF"
if [[ $INSTALL_RC -eq 0 ]]; then ok upgrade-rc0 "second install exit 0"; else bad upgrade-rc0 "exit $INSTALL_RC: $INSTALL_OUT"; fi
UPGRADE_LINES=$(printf '%s\n' "$INSTALL_OUT" | wc -l)
if [[ $UPGRADE_LINES -eq 1 ]] && grep -q -- "done: run" <<< "$INSTALL_OUT"; then
    ok upgrade-idempotent "second install reported no changes"
else
    bad upgrade-idempotent "second install output ($UPGRADE_LINES lines): $INSTALL_OUT"
fi
TREE_AFTER=$(find "$PF" -path "$PF/.git" -prune -o -type f -exec sha256sum {} + | sort)
if [[ $TREE_BEFORE = "$TREE_AFTER" ]]; then
    ok upgrade-tree-unchanged "every installed byte is unchanged"
else
    bad upgrade-tree-unchanged "the second install changed files"
fi
png_check upgrade-png-exact-12
INST_MODE=$(stat -c %a "$OCP/skills/issue-tracking/scripts/issue.sh")
if [[ $INST_MODE = 755 ]]; then
    ok upgrade-issue-sh-still-755 "installed wrapper is still 755"
else
    bad upgrade-issue-sh-still-755 "installed wrapper mode is $INST_MODE"
fi

printf 'corrupted\n' >> "$OCP/agents/lead.md"
install_run "$PF"
AGENT_SHA=$(git hash-object -- "$STAGE/kit/agents/lead.md")
INSTALLED_SHA=$(git hash-object -- "$OCP/agents/lead.md")
if [[ $INSTALL_RC -eq 0 && $INSTALLED_SHA = "$AGENT_SHA" ]] && grep -q -- "write .opencode/agents/lead.md" <<< "$INSTALL_OUT"; then
    ok upgrade-kit-agent-restored "a corrupted kit-owned agent is replaced from the kit"
else
    bad upgrade-kit-agent-restored "rc=$INSTALL_RC sha=$INSTALLED_SHA out=$INSTALL_OUT"
fi

printf 'corrupted\n' >> "$OCP/skills/issue-tracking/scripts/issue.py"
install_run "$PF"
CORE_SHA=$(git hash-object -- "$STAGE/kit/skills/issue-tracking/scripts/issue.py")
INSTALLED_CORE=$(git hash-object -- "$OCP/skills/issue-tracking/scripts/issue.py")
if [[ $INSTALL_RC -eq 0 && $INSTALLED_CORE = "$CORE_SHA" ]] && grep -q -- "replace .opencode/skills/issue-tracking/" <<< "$INSTALL_OUT"; then
    ok upgrade-kit-skill-restored "a corrupted kit-owned skill file is replaced from the index bytes"
else
    bad upgrade-kit-skill-restored "rc=$INSTALL_RC sha=$INSTALLED_CORE out=$INSTALL_OUT"
fi

printf 'project-owned edits stay\n' >> "$OCP/skills/project-tools/SKILL.md"
PT_SHA_BEFORE=$(sha256sum "$OCP/skills/project-tools/SKILL.md" | cut -d' ' -f1)
install_run "$PF"
PT_SHA_AFTER=$(sha256sum "$OCP/skills/project-tools/SKILL.md" | cut -d' ' -f1)
if [[ $INSTALL_RC -eq 0 && $PT_SHA_BEFORE = "$PT_SHA_AFTER" ]] && ! grep -q -- "project-tools" <<< "$INSTALL_OUT"; then
    ok upgrade-project-owned-kept "a project-owned file is never overwritten"
else
    bad upgrade-project-owned-kept "rc=$INSTALL_RC out=$INSTALL_OUT"
fi

# ------------------------------------------------------------- --no-gitignore
section "--no-gitignore leaves .gitignore alone; user rules decide the destinations"
NA=$TMPFS/proj-noign-a
mkdir -p "$NA"
printf 'mine\n' > "$NA/.gitignore"
install_run "$NA" --no-gitignore
if [[ $INSTALL_RC -eq 0 ]] && cmp -s "$NA/.gitignore" <(printf 'mine\n') \
    && ! grep -q -- "fleet:begin" "$NA/.gitignore"; then
    ok noign-existing-unchanged "an existing .gitignore is untouched"
else
    bad noign-existing-unchanged "rc=$INSTALL_RC content: $(cat "$NA/.gitignore")"
fi
NB=$TMPFS/proj-noign-b
mkdir -p "$NB"
git -C "$NB" init -q
install_run "$NB" --no-gitignore
if [[ $INSTALL_RC -eq 0 && ! -e "$NB/.gitignore" ]]; then
    ok noign-absent-not-created "no .gitignore is created"
else
    bad noign-absent-not-created "rc=$INSTALL_RC"
fi
# R1: missing rules. The user supplied no ignore rules, so every actual
# destination is exposed; the default installer rules are not a substitute.
IGN_FAIL=""
for probe in "${DESTINATIONS[@]}"; do
    [[ $(ci "$NB" noindex "$probe") = 1 ]] || IGN_FAIL="$IGN_FAIL noindex:$probe"
    [[ $(ci "$NB" default "$probe") = 1 ]] || IGN_FAIL="$IGN_FAIL default:$probe"
done
if [[ -z $IGN_FAIL ]]; then
    ok noign-missing-rules-exposed "no user rules: every destination is not ignored"
else
    bad noign-missing-rules-exposed "${IGN_FAIL# }"
fi
# R1: valid user rules supplied before install stay untouched, and the
# destinations are ignored under the user's own rules.
NC=$TMPFS/proj-noign-c
mkdir -p "$NC"
git -C "$NC" init -q
printf '%s\n' '.opencode/' > "$NC/.gitignore"
install_run "$NC" --no-gitignore
IGN_OK=1
for probe in "${DESTINATIONS[@]}"; do
    [[ $(ci "$NC" noindex "$probe") = 0 ]] || IGN_OK=0
    [[ $(ci "$NC" default "$probe") = 0 ]] || IGN_OK=0
done
if [[ $INSTALL_RC -eq 0 && $IGN_OK -eq 1 ]] \
    && cmp -s "$NC/.gitignore" <(printf '.opencode/\n') \
    && ! grep -q -- "fleet:begin" "$NC/.gitignore"; then
    ok noign-valid-user-rules "user rules untouched; every destination ignored under them"
else
    bad noign-valid-user-rules "rc=$INSTALL_RC ignored-ok=$IGN_OK content: $(cat "$NC/.gitignore")"
fi

# -------------------------------------------------------------------- overlay
section "overlay overrides a deny rule"
PO=$TMPFS/proj-overlay
mkdir -p "$PO/.opencode"
cat > "$PO/.opencode/opencode.project.jsonc" <<'JSONC'
{
  // I1 fixture: override the kit's direct-core deny to show overlay precedence.
  "websearch": true,
  "permissions": [
    { "action": "shell", "resource": "*issue.py*", "effect": "allow" }
  ]
}
JSONC
install_run "$PO"
if [[ $INSTALL_RC -eq 0 ]]; then ok overlay-rc0 "exit 0"; else bad overlay-rc0 "exit $INSTALL_RC: $INSTALL_OUT"; fi
if CFG=$(python3 "$ROOT/py/config.py" overlay "$PO/.opencode/opencode.jsonc" "$STAGE/kit/opencode.jsonc" 2>&1); then
    ok overlay-merged "$CFG; the override lands after the deny it overrides"
else
    bad overlay-merged "$CFG"
fi

# ---------------------------------------------- exclusions overridden by rules
section "exclusions overridden: user negations after the fleet block"
PRJ=$TMPFS/proj-overridden
mkdir -p "$PRJ"
git -C "$PRJ" init -q
git -C "$PRJ" remote add origin https://github.com/demo/widget
install_run "$PRJ"
if [[ $INSTALL_RC -ne 0 ]]; then bad overridden-install "exit $INSTALL_RC: $INSTALL_OUT"; else
    printf '%s\n' '!.opencode/issue-tracking/' '!.opencode/issue-denylist.txt' '!.opencode/plan/' >> "$PRJ/.gitignore"
    OK=1
    for probe in "${DESTINATIONS[@]}"; do
        [[ $(ci "$PRJ" noindex "$probe") = 1 ]] || OK=0
        [[ $(ci "$PRJ" default "$probe") = 1 ]] || OK=0
    done
    if [[ $OK -eq 1 ]]; then
        ok overridden-probes-not-ignored "the negations re-include every R1 destination"
    else
        bad overridden-probes-not-ignored "a destination is still ignored"
    fi
    TRACKED=$(git -C "$PRJ" ls-files -- "$LISTED_STATE" "$LISTED_DRAFT" ".opencode/issue-denylist.txt")
    if [[ -z $TRACKED ]]; then
        ok overridden-paths-untracked "overridden paths are still untracked"
    else
        bad overridden-paths-untracked "tracked: $TRACKED"
    fi
    run_pty "$PRJ" "exec '$PRJ/.opencode/skills/issue-tracking/scripts/issue.sh' approve 2>&1"
    if [[ $PTY_RC -ne 0 ]] && grep -q -- "a private local path is not ignored by Git" <<< "$PTY_OUT"; then
        ok gate-overridden-refuses "the real gate refuses when the exclusion is overridden (exit $PTY_RC)"
    else
        bad gate-overridden-refuses "exit $PTY_RC output: $PTY_OUT"
    fi
    if [[ ! -e "$PRJ/$LISTED_STATE" ]]; then
        ok gate-overridden-wrote-nothing "no state directory appeared"
    else
        bad gate-overridden-wrote-nothing "the refused approve created state"
    fi
fi

# ------------------------------------------------- exclusions tracked + gate
section "exclusions tracked: the gate refuses on a tracked state path"
PT=$TMPFS/proj-tracked
mkdir -p "$PT"
git -C "$PT" init -q
git -C "$PT" remote add origin https://github.com/demo/widget
install_run "$PT"
if [[ $INSTALL_RC -ne 0 ]]; then bad tracked-install "exit $INSTALL_RC: $INSTALL_OUT"; else
    mkdir -p "$PT/$LISTED_STATE"
    printf 'tracked-state\n' > "$PT/$LISTED_STATE/approval.json"
    git -C "$PT" add -f "$LISTED_STATE/approval.json"
    TRACKED=$(git -C "$PT" ls-files -- "$LISTED_STATE")
    if [[ -n $TRACKED ]]; then
        ok tracked-state-in-index "the state path is tracked; the gate's tracked condition fires"
    else
        bad tracked-state-in-index "the state path is not tracked"
    fi
    # The actual index forbids the ignore gate: default check-ignore refuses a
    # tracked path. Reported, not weakened. The pattern still matches
    # (--no-index); the gate refuses through its tracked check.
    [[ $(ci "$PT" default "$DEST_APPROVAL") = 1 ]] \
        && ok tracked-default-check-ignore-refuses "default check-ignore refuses the tracked path (rc 1)" \
        || bad tracked-default-check-ignore-refuses "default check-ignore did not refuse"
    [[ $(ci "$PT" noindex "$DEST_APPROVAL") = 0 ]] \
        && ok tracked-noindex-still-matches "the ignore pattern still matches; the tracked check is what refuses" \
        || bad tracked-noindex-still-matches "the pattern stopped matching"
    SHA_BEFORE=$(sha256sum "$PT/$LISTED_STATE/approval.json" | cut -d' ' -f1)
    run_pty "$PT" "exec '$PT/.opencode/skills/issue-tracking/scripts/issue.sh' approve 2>&1"
    SHA_AFTER=$(sha256sum "$PT/$LISTED_STATE/approval.json" | cut -d' ' -f1)
    if [[ $PTY_RC -ne 0 ]] && grep -q -- "a private local path is tracked by Git" <<< "$PTY_OUT" \
        && ! grep -q -- "cannot read from GitHub" <<< "$PTY_OUT" \
        && [[ $SHA_BEFORE = "$SHA_AFTER" ]]; then
        ok gate-tracked-refuses "the real gate refuses before any read or write (exit $PTY_RC); state bytes unchanged"
    else
        bad gate-tracked-refuses "exit $PTY_RC output: $PTY_OUT"
    fi
fi

# ------------------------------- actual destinations: the gate rechecks them (R1)
section "actual destinations: the installed gate checks the R1 destination table"
PX=$TMPFS/proj-destinations
mkdir -p "$PX"
git -C "$PX" init -q
git -C "$PX" remote add origin https://github.com/demo/widget
# Ignore rules covering only the three legacy probe paths: locks, temporaries,
# task state and the selected event body stay exposed (old-probes-only shape).
printf '%s\n' \
    "/.opencode/issue-tracking/approval.json" \
    "/.opencode/issue-denylist.txt" \
    "/.opencode/plan/demo.issue/title.txt" > "$PX/.gitignore"
install_run "$PX" --no-gitignore
if [[ $INSTALL_RC -ne 0 ]]; then
    bad destinations-install "exit $INSTALL_RC: $INSTALL_OUT"
else
    ok destinations-install "installed under the legacy-only rules"
    PREM=""
    for probe in "$DEST_TITLE" "$DEST_DENYLIST" "$DEST_APPROVAL"; do
        [[ $(ci "$PX" noindex "$probe") = 0 ]] || PREM="$PREM legacy-exposed:$probe"
    done
    for probe in "${DESTINATIONS[@]}"; do
        if [[ $probe != "$DEST_TITLE" && $probe != "$DEST_DENYLIST" && $probe != "$DEST_APPROVAL" ]]; then
            [[ $(ci "$PX" noindex "$probe") = 1 ]] || PREM="$PREM covered-by-legacy-rules:$probe"
        fi
    done
    if [[ -z $PREM ]]; then
        ok destinations-premise "only the three legacy probes are ignored; the rest of the table is exposed"
    else
        bad destinations-premise "${PREM# }"
    fi
    run_pty "$PX" "exec '$PX/.opencode/skills/issue-tracking/scripts/issue.sh' approve 2>&1"
    if [[ $PTY_RC -ne 0 ]] \
        && grep -q -- "a private local path is not ignored by Git" <<< "$PTY_OUT" \
        && ! grep -q -- "cannot read from GitHub" <<< "$PTY_OUT"; then
        ok gate-destinations-refuses "the installed gate refuses an unignored destination outside the legacy three (exit $PTY_RC)"
    else
        bad gate-destinations-refuses "exit $PTY_RC output: $PTY_OUT"
    fi
    if [[ ! -e "$PX/.opencode/issue-tracking" ]]; then
        ok gate-destinations-wrote-nothing "no state directory appeared"
    else
        bad gate-destinations-wrote-nothing "the refused approve created state"
    fi
fi

# ------------------------------------------------------- installer refusal gates
section "installer refuses forbidden targets"
install_run "$STAGE"
if [[ $INSTALL_RC -ne 0 ]] && grep -q -- "refusing to install into the kit repository itself" <<< "$INSTALL_OUT" \
    && [[ ! -e "$STAGE/.opencode" ]]; then
    ok refuse-self-install "installing into the kit repository is refused; nothing written"
else
    bad refuse-self-install "rc=$INSTALL_RC out=$INSTALL_OUT"
fi
install_run "$TMPFS/no-such-project"
if [[ $INSTALL_RC -ne 0 ]] && grep -q -- "not a directory" <<< "$INSTALL_OUT"; then
    ok refuse-not-a-directory "a missing project directory is refused"
else
    bad refuse-not-a-directory "rc=$INSTALL_RC out=$INSTALL_OUT"
fi

# ------------------------------------------------------------ clone untouched
section "the clone is untouched"
INDEX_AFTER=$(sha256sum "$CLONE/.git/index" | cut -d' ' -f1)
if [[ $INDEX_BEFORE = "$INDEX_AFTER" ]] && [[ ! -e "$CLONE/.git/index.lock" ]]; then
    ok clone-index-unchanged "the clone index hash is unchanged; no index.lock"
else
    bad clone-index-unchanged "before=$INDEX_BEFORE after=$INDEX_AFTER"
fi

printf '\n== summary: %s passed, %s failed ==\n' "$PASS_N" "$FAIL_N"
[[ $FAIL_N -eq 0 ]] || exit 1
exit 0