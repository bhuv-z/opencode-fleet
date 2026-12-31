#!/usr/bin/env python3
"""Permission-rule matrix for issue-tracking (plan step P1, acceptance A2).

Run only through the isolated launcher (tests/issue-tracking/isolate.sh), strictly offline:

    python3 tests/issue-tracking/permissions/check.py [--evidence DIR] [--strict]

It installs the kit into two disposable projects (default, and with an overriding
`.opencode/opencode.project.jsonc` overlay), loads the generated `.opencode/opencode.jsonc`
of each, and evaluates a table of commands and paths with a Python model of the matcher.

THIS IS AN APPROXIMATION OF THE MATCHER, NOT LIVE OPENCODE BEHAVIOUR. A5.2 (harmless live
commands in a real session) stays a merge blocker whatever this prints.

Target and sources (change M0-1: installed OpenCode v2.6.7; supersedes the v2.4.5 text in plan A2)
-------------------------------------------------------------------------------------------------
Retrieved once, unauthenticated, read-only; saved verbatim with SHA-256 digests under
.opencode/scratch/issue-tracking/run/M0/ (M0-commands.txt, sha256sum.txt). Never executed.
Official repository, tag v2.6.7 (https://raw.githubusercontent.com/anomalyco/opencode/v2.6.7/<path>):
  packages/core/src/util/wildcard.ts       Wildcard.match                    (EVIDENCE below)
  packages/core/src/permission/policy.ts   last match wins, deny>ask>allow, no match -> ask
  packages/core/src/shell/permissions.ts   scanner failure + any shell deny -> UnverifiableError
  packages/core/src/shell/parse.ts         command resources, declarations skipped
  packages/core/src/shell/scan.ts          resource = raw trimmed source span; operators; nested
  packages/core/src/file-access.ts         internal paths are Location-relative resources
Official V2 documentation: https://opencode.ai/docs/permissions/ (sha256 in EVIDENCE).

Discrepancies and open points, all marked UNVERIFIED or UNRESOLVED in the output
------------------------------------------------------------------------------
1. Plan A2 names v2.4.5 and "bash" semantics; the installed target is v2.6.7, whose actions
   are V2 `shell`/`edit` in a `permissions` array (the kit config already uses them).
2. The docs page carries no version stamp. Matching it to tag v2.6.7 is not verified.
3. The base policy (`* * allow`, docs "Defaults") is documented but its source was not among
   the retrieved files. Every row decided only by that base rule is UNVERIFIED.
4. Only the bash dialect of the scanner is modelled. zsh and PowerShell are not.
5. Whether a leading `NAME=value` assignment is part of the scanned resource is read, not
   proven; rows with assignments are evaluated under both readings and must agree.
6. Quoting tricks, dynamic evaluation and symlinked aliases are rows marked GAP or LIVE:
   recorded, never counted as passes.

Labels: S = split-command (the scanner splits the string at `; & | && || |&` and newline and
every command is evaluated, most restrictive effect wins); W = whole-command (the raw string
is evaluated as one resource: a stricter stand-in that guards against a scanner that fails to
split). Expectations for S and W are separate rows.
"""

# ruff: noqa: E501, PLR0911, PLR0912, PLR0915, PLR2004
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess  # nosec B404
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
TAG = "v2.6.7"
RAW = f"https://raw.githubusercontent.com/anomalyco/opencode/{TAG}/"
DOCS = "https://opencode.ai/docs/permissions/"

# (saved file name in run/M0, source URL, sha256 recorded by M0)
EVIDENCE = [
    ("docs-permissions.html", DOCS,
     "03851d6c3882a5deff352f449465eaf7ce9c7110a3729f411dbd06d765bbb79f"),
    ("src_packages_core_src_util_wildcard.ts", RAW + "packages/core/src/util/wildcard.ts",
     "6360c790f52d025a061ebf0cdca5c4bc380b1b1f07cbab768998e36ca5171ad7"),
    ("src_packages_core_src_permission_policy.ts", RAW + "packages/core/src/permission/policy.ts",
     "570f5ec13742432d42b22bf5b1cb81b5245f2b54bc926e4f13e68c711a775b29"),
    ("src_packages_core_src_shell_permissions.ts", RAW + "packages/core/src/shell/permissions.ts",
     "36e6489332aa9794110c5ae1a6c40070f75beb0ba900d6ff0c88504c17818a9d"),
    ("src_packages_core_src_shell_parse.ts", RAW + "packages/core/src/shell/parse.ts",
     "d34114f6c9767a1d98d484d5746e5a1474eaf0522b7a2af9c2aac274508f8f9e"),
    ("src_packages_core_src_shell_scan.ts", RAW + "packages/core/src/shell/scan.ts",
     "d66e01ef43ddd1147f62cf13b273c4d08ad77a56c4cd6d6da894b069611e8d3a"),
    ("src_packages_core_src_file-access.ts", RAW + "packages/core/src/file-access.ts",
     "d637ed109c0b397fe4ce979f710647997e1e2eafdf75ce35e84759b4325664b7"),
]

# Assumption id -> (support, where). support: "source" | "docs" | "unverified".
# A row's status is the weakest support among its assumptions (see status()).
SUPPORT = {
    "WILDCARD": ("source", "util/wildcard.ts match(): `*`->`.*`, `?`->`.`, trailing ` *` optional, dotall"),
    "POLICY": ("source", "permission/policy.ts matchLast/evaluate/evaluateAll: findLast, no match=ask, deny>ask>allow"),
    "ORDER": ("docs", "docs 'Matching': rules combined in order, global appended after defaults; install.py appends overlay"),
    "SPLIT": ("source", "shell/scan.ts L33, L796, L2310-2318 operators; docs Actions: compound commands give several resources"),
    "RAW": ("source", "shell/scan.ts L387: resource = raw source span, trimmed; wrappers are not stripped"),
    "NEST": ("source", "shell/scan.ts nestedCommands (L176, L476, L581, L1310-1323): substitutions emitted as extra commands"),
    "OPAQUE": ("source", "shell/permissions.ts: scan failure + shell deny -> UnverifiableError; docs 'Scanner'"),
    "EDITRES": ("source", "file-access.ts L260-L280: internal path = Location-relative resource; docs Actions table"),
    "TOOLMAP": ("docs", "docs Actions table: action `edit` covers edit, write and patch"),
    "CASE": ("source", "permission/policy.ts ignoresCase: path actions ignore case on darwin/win32, not on Linux"),
    "BASE": ("unverified", "docs 'Defaults' base `* * allow`; its source was not retrieved (discrepancy 3)"),
    "ASSIGN": ("unverified", "whether a leading NAME=value is inside the resource is read, not proven (discrepancy 5)"),
    "GAP": ("unresolved", "no rule covers this form; current outcome recorded, not a pass"),
    "LIVE": ("unresolved", "needs the installed runtime (A5.2); not evaluated here"),
}

BASE_RULES = [  # docs "Defaults", in order
    ("*", "*", "allow"),
    ("read", "*.env", "ask"),
    ("read", "*.env.*", "ask"),
    ("read", "*.env.example", "allow"),
]

PATH_ACTIONS = ("external_directory", "read", "edit")


# --------------------------------------------------------------------------- matcher model
def wildcard(text: str, pattern: str, ignore_case: bool = False) -> bool:
    """Port of Wildcard.match (util/wildcard.ts, v2.6.7)."""
    text = text.replace("\\", "/")
    out = []
    for ch in pattern.replace("\\", "/"):
        if ch == "*":
            out.append(".*")
        elif ch == "?":
            out.append(".")
        elif ch in ".+^${}()|[]\\":
            out.append("\\" + ch)
        else:
            out.append(ch)
    body = "".join(out)
    if body.endswith(" .*"):
        body = body[:-3] + "( .*)?"
    flags = re.DOTALL | (re.IGNORECASE if ignore_case else 0)
    return re.match("^" + body + r"\Z", text, flags) is not None


def evaluate(rules, action, resource, ignore_case=False):
    """Last matching rule wins; no match asks. Returns (index, effect)."""
    ic = ignore_case if action in PATH_ACTIONS else False
    for i in range(len(rules) - 1, -1, -1):
        r_action, r_resource, effect = rules[i]
        if wildcard(action, r_action) and wildcard(resource, r_resource, ic):
            return i, effect
    return -1, "ask"


def lattice(effects):
    if "deny" in effects:
        return "deny"
    if "ask" in effects:
        return "ask"
    return "allow"


def has_deny(rules, action):
    """policy.ts reachableEffects fold for a single ruleset."""
    reachable = {"ask"}
    for r_action, r_resource, effect in rules:
        if not wildcard(action, r_action):
            continue
        if re.match(r"^\*+(?: \*)?$", r_resource):
            reachable = {effect}
        else:
            reachable.add(effect)
    return "deny" in reachable


# --------------------------------------------------------------------------- scanner model (bash only)
COMPOUND = {"if", "for", "while", "until", "case", "select", "function"}


def _match_paren(cmd: str, start: int):
    """Index of the `)` closing the `(` before `start`, or None."""
    depth, i, q = 1, start, None
    while i < len(cmd):
        ch = cmd[i]
        if q:
            if ch == "\\" and q == '"':
                i += 1
            elif ch == q:
                q = None
        elif ch in "'\"":
            q = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return None


def scan(cmd: str):
    """Approximate shell/scan.ts. Returns (commands, opaque_reason or None)."""
    commands, nested = [], []
    segments, start, i, q = [], 0, 0, None
    while i < len(cmd):
        ch = cmd[i]
        if q == "'":
            q = None if ch == "'" else q
            i += 1
            continue
        if ch == "\\":
            i += 2
            continue
        sub = None
        if cmd.startswith("$(", i):
            end = _match_paren(cmd, i + 2)
            if end is None:
                return [], "command-substitution"
            sub, nxt = cmd[i + 2:end], end + 1
        elif ch == "`":
            end = cmd.find("`", i + 1)
            if end < 0:
                return [], "unterminated-quote"
            sub, nxt = cmd[i + 1:end], end + 1
        if sub is not None:
            inner, reason = scan(sub)
            if reason:
                return [], reason
            nested.extend(inner)
            i = nxt
            continue
        if q == '"':
            q = None if ch == '"' else q
            i += 1
            continue
        if ch in "'\"":
            q = ch
        elif ch in ";\n":
            segments.append(cmd[start:i])
            start = i + 1
        elif ch in "&|":
            redirect = (ch == "&" and (cmd[i - 1:i] in ("<", ">") or cmd[i + 1:i + 2] == ">"))
            if not redirect:
                segments.append(cmd[start:i])
                if cmd[i + 1:i + 2] in ("&", "|") and cmd[i + 1:i + 2] != "":
                    i += 1
                start = i + 1
        i += 1
    if q:
        return [], "unterminated-quote"
    segments.append(cmd[start:])
    for raw in segments:
        seg = raw.strip(" \t\n")
        if not seg:
            continue
        first = seg.split(None, 1)[0]
        if seg[0] in "({" or first in COMPOUND:
            return [], "compound-command"
        commands.append(seg)
    return commands + nested, None


# --------------------------------------------------------------------------- rows
@dataclass
class Row:
    id: str
    kind: str          # S, W, E, X, GAP, LIVE
    subject: object    # command string, path, [paths], or (action, resource)
    default: str
    overlay: str
    assumes: tuple = ()
    note: str = ""
    alts: tuple = ()   # alternative readings of the same command; all must agree
    ignore_case: bool = False
    extra: dict = field(default_factory=dict)


def outcome(rules, row, whole=False):
    """Returns (outcome, base_dependent)."""
    if row.kind == "E":
        paths = row.subject if isinstance(row.subject, list) else [row.subject]
        hits = [evaluate(rules, "edit", p, row.ignore_case) for p in paths]
        return _combine(hits)
    if row.kind == "X":
        action, resource = row.subject
        return _combine([evaluate(rules, action, resource)])
    readings = (row.subject,) + tuple(row.alts)
    results = []
    for text in readings:
        if whole:
            resources = [text]
        else:
            resources, reason = scan(text)
            if reason:
                if has_deny(rules, "shell"):
                    results.append(("unverifiable", False))
                    continue
                resources = [text]
                hits = [evaluate(rules, "external_directory", "*"), evaluate(rules, "shell", text)]
                results.append(_combine(hits))
                continue
        results.append(_combine([evaluate(rules, "shell", r) for r in resources]))
    first = results[0]
    if any(r[0] != first[0] for r in results):
        return "readings-disagree:" + ",".join(r[0] for r in results), False
    return first[0], any(r[1] for r in results)


def _combine(hits):
    final = lattice([e for _, e in hits])
    base_only = not any(i >= len(BASE_RULES) and e == final for i, e in hits)
    return final, base_only


def build_rows():
    S = []
    ST = ".opencode/issue-tracking/"
    SK = ".opencode/skills/issue-tracking/scripts/"

    def add(*a, **k):
        S.append(Row(*a, **k))

    core = ("WILDCARD", "POLICY", "ORDER", "RAW")
    split = core + ("SPLIT",)
    # --- read boundaries (standalone)
    for n, (cmd, exp) in enumerate([
        ("gh issue view 1", "allow"), ("gh issue view", "allow"), ("gh issue list --state open", "allow"),
        ("gh issue list", "allow"), ("gh pr view 3", "allow"), ("gh pr list", "allow"),
        ("gh pr diff 3", "allow"), ("gh pr checks 3", "allow"),
        ("gh issue viewer 1", "deny"), ("gh issue listing", "deny"), ("gh pr viewing", "deny"),
        ("gh pr create --title t", "ask"), ("gh pr create", "ask"),
    ]):
        add(f"read.{n:02d}", "S", cmd, exp, "allow", split, "standalone read or boundary")
    # --- standalone writes and other gh
    for n, cmd in enumerate([
        "gh issue create --title t", "gh issue comment 1 --body x", "gh issue close 1", "gh issue edit 1",
        "gh api repos/o/r/issues -X POST", "gh pr merge 1", "gh auth token", "gh",
    ]):
        add(f"write.{n:02d}", "S", cmd, "deny", "allow", split, "standalone gh write")
    # --- wrapped gh (raw text keeps the wrapper)
    for n, (cmd, alts, note) in enumerate([
        ("env gh issue create", (), "env wrapper"),
        ("command gh issue create", (), "command wrapper"),
        ("/usr/bin/gh issue create", (), "absolute path"),
        ("GH_TOKEN=x gh issue create", ("gh issue create",), "assignment prefix"),
        ("env gh issue view 1", (), "wrapped read is denied (stricter)"),
        ("bash -c 'gh issue create'", (), "single-quoted body"),
        ('sh -c "gh issue create"', (), "double-quoted body"),
        ("xargs gh issue create", (), "xargs"),
        ("time gh issue create", (), "time"),
        ("\\gh issue create", (), "escaped name: wildcard.ts turns \\ into /, so */gh * matches"),
    ]):
        asm = split + (("ASSIGN",) if alts else ())
        add(f"wrap.{n:02d}", "S", cmd, "deny", "allow", asm, note, alts=alts)
    # --- chains: split and whole labels
    chains = [
        ("gh issue view 1; gh issue create", "semicolon"),
        ("gh issue view 1 && gh issue create", "and"),
        ("gh issue view 1 || gh pr merge 1", "or"),
        ("gh issue view 1 | gh issue create", "pipe"),
        ("gh issue view 1\ngh issue create", "newline"),
        ("gh issue view 1;gh issue create", "tight semicolon"),
        ("gh issue view 1&&gh issue create", "tight and"),
        ("gh issue view 1|gh issue create", "tight pipe"),
        (f"gh issue view 1; bash {SK}issue.sh approve", "read then approve"),
        ("gh issue view 1 && python3 -I -S issue.py approve", "read then core"),
        (f"gh issue view 1\nbash {SK}issue.sh revoke", "read then revoke, newline"),
        ("echo y | bash issue.sh approve", "pipe into approve"),
        (f"gh issue view 1; bash {SK}issue.sh resolve task confirm", "read then resolve"),
        ("gh issue view 1 && python3 -I -S issue.py resolve task abandon", "read then core resolve"),
    ]
    for n, (cmd, note) in enumerate(chains):
        add(f"chain.{n:02d}.S", "S", cmd, "deny", "allow", split, note)
        add(f"chain.{n:02d}.W", "W", cmd, "deny", "allow", core, note)
    add("chain.benign.S", "S", "gh issue view 1 | head -5", "allow", "allow", split, "read piped to head")
    add("chain.benign.W", "W", "gh issue view 1 | head -5", "allow", "allow", core, "read piped to head")
    # --- nested and compound
    add("nest.00", "S", "echo $(gh issue create)", "deny", "allow", split + ("NEST",), "substitution")
    add("nest.01", "S", "echo `gh issue create`", "deny", "allow", split + ("NEST",), "backticks")
    add("nest.02", "S", "echo $(bash issue.sh approve)", "deny", "allow", split + ("NEST",), "approve in substitution")
    add("opaque.00", "S", "(gh issue create)", "unverifiable", "deny", core + ("OPAQUE",),
        "compound command; overlay's blanket allow removes the shell deny, external_directory * still denies")
    add("opaque.01", "S", "(bash issue.sh approve)", "unverifiable", "deny", core + ("OPAQUE",), "subshell")
    # --- terminal-only commands and the direct core
    term = [
        ("issue.sh approve", "bare"), (f"bash {SK}issue.sh approve", "with bash"),
        (f"{SK}issue.sh enroll task 12", "enroll"), ("./issue.sh revoke", "revoke"),
        (f"env X=1 /abs/proj/{SK}issue.sh revoke task", "env and absolute path"),
        ("bash -c 'issue.sh approve'", "quoted body"),
        ("python3 -I -S issue.py open t", "direct core"), ("python3 issue.py", "direct core, bare"),
        ("sh $(dirname x)/issue.sh approve", "path from substitution"),
        (f"cd {SK} && ./issue.sh approve", "cd then approve"),
        ("issue.sh approved-list", "over-block: prefix of a longer word"),
        (f"bash {SK}issue.sh resolve task confirm", "resolve through wrapper"),
        ("python3 -I -S issue.py resolve task abandon", "resolve through core"),
    ]
    for n, (cmd, note) in enumerate(term):
        add(f"term.{n:02d}.S", "S", cmd, "deny", "allow", split, note)
        add(f"term.{n:02d}.W", "W", cmd, "deny", "allow", core, note)
    for n, cmd in enumerate([
        "issue.sh open t", f"bash {SK}issue.sh comment t step-S2", f"bash {SK}issue.sh closes-line t",
        f"bash {SK}issue.sh tick t step-S2", f"bash {SK}issue.sh close t",
    ]):
        add(f"script.{n:02d}", "S", cmd, "allow", "allow", split, "permitted script operation")
    # --- gaps: recorded, never a pass
    for n, (cmd, note) in enumerate([
        ("issue.sh  approve", "two spaces"), ('issue.sh "approve"', "quoted word"),
        ("issue.sh -- approve", "option before word"),
        ('"gh" issue create', "quoted program name"),
        ('bash -c "$(printf g)h issue create"', "dynamic program name"),
        ("$(printf %s g)h issue create", "program built by substitution"),
        ("echo '{}' > .opencode/issue-tracking/approval.json", "shell write to state"),
        ("gh issue view 1 > .opencode/issue-tracking/approval.json", "read redirected into state"),
        ("rm -rf .opencode/issue-tracking", "shell delete of state"),
        # The `$S` variable form (W1-1 gap 2, A5.2): the consent denies match the
        # literal `issue.sh approve` / `issue.sh resolve`; a variable hides the name.
        (f"S={SK}issue.sh; bash $S approve",
         "known gap: $S hides 'issue.sh approve', so the issue-specific deny does "
         "not match; terminal guard is the backstop; UNRESOLVED, not a pass or live claim"),
        (f"S={SK}issue.sh; bash $S resolve task confirm",
         "known gap: $S hides 'issue.sh resolve', so the issue-specific deny does "
         "not match; terminal guard is the backstop; UNRESOLVED, not a pass or live claim"),
    ]):
        add(f"gap.{n:02d}", "GAP", cmd, "allow", "allow", split + ("GAP",), note)
    # --- other GitHub paths and kit rules
    add("kit.00", "S", "curl https://api.github.com/user", "deny", "allow", split, "api host")
    add("kit.01", "S", "git credential fill", "deny", "allow", split, "credential helper")
    add("kit.02", "S", "git -C other status", "deny", "allow", split, "git -C")
    add("kit.03", "S", "cat ~/.ssh/id_ed25519", "deny", "allow", split, "home path")
    # --- benign controls: must not be blocked
    for n, cmd in enumerate(["git status", "ls ghidra", "echo ghost", "git log gh-pages", "python3 -m pytest -q"]):
        add(f"benign.{n:02d}", "S", cmd, "allow", "allow", split, "false-positive control")
    # --- non-shell controls
    for n, (a, r) in enumerate([("webfetch", "https://x.test/"), ("websearch", "q"), ("roamr-visible_open", "*")]):
        add(f"other.{n:02d}", "X", (a, r), "deny", "deny", ("WILDCARD", "POLICY", "ORDER"), "unchanged deny")
    # --- edit: state files, nested, tools, platforms
    for tool in ("edit", "write", "patch"):
        add(f"state.{tool}.00", "E", ST + "approval.json", "deny", "allow", ("WILDCARD", "POLICY", "ORDER", "EDITRES", "TOOLMAP"),
            f"{tool} tool, top-level record")
        add(f"state.{tool}.01", "E", ST + "tasks/t.json", "deny", "allow", ("WILDCARD", "POLICY", "ORDER", "EDITRES", "TOOLMAP"),
            f"{tool} tool, nested record")
    ec = ("WILDCARD", "POLICY", "ORDER", "EDITRES")
    add("state.10", "E", ST + "locks/t.lock", "deny", "allow", ec, "lock file")
    add("state.11", "E", ST, "deny", "allow", ec, "folder path with trailing slash")
    add("state.12", "E", "src/.opencode/issue-tracking/x", "deny", "allow", ec, "nested project folder")
    add("state.13", "E", "/abs/proj/.opencode/issue-tracking/x", "deny", "allow", ec, "absolute form")
    add("state.14", "E", ".opencode\\issue-tracking\\approval.json", "deny", "allow", ec, "backslashes normalise to /")
    add("state.15", "E", [ST + "a.json", "README.md"], "deny", "allow", ec, "patch touching state and another file")
    add("state.20", "E", ".opencode/issue-tracking", "allow", "allow", ec, "boundary: no trailing slash")
    add("state.21", "E", ".opencode/issue-tracking-notes.md", "allow", "allow", ec, "boundary: sibling name")
    add("state.22", "E", ".opencode/plan/t.issue/title.txt", "allow", "allow", ec, "drafts stay writable")
    add("state.23", "E", ".opencode/skills/issue-tracking/SKILL.md", "allow", "allow", ec, "skill folder is not state")
    add("state.30", "E", ".OPENCODE/ISSUE-TRACKING/approval.json", "allow", "allow", ec + ("CASE",),
        "Linux: case-sensitive")
    add("state.31", "E", ".OPENCODE/ISSUE-TRACKING/approval.json", "deny", "allow", ec + ("CASE",),
        "darwin/win32: case-insensitive", ignore_case=True)
    add("state.40", "LIVE", "alias folder that is a symlink to the state folder", "?", "?", ("LIVE",),
        "internal symlink handling by the installed runtime is not established offline")
    return S


# --------------------------------------------------------------------------- install and load
def load_installed(project: Path):
    text = (project / ".opencode" / "opencode.jsonc").read_text(encoding="utf-8")
    body = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("//"))
    return json.loads(body)["permissions"]


def install(project: Path, overlay: dict | None, env: dict):
    project.mkdir(parents=True)
    if overlay is not None:
        (project / ".opencode").mkdir()
        (project / ".opencode" / "opencode.project.jsonc").write_text(json.dumps(overlay), encoding="utf-8")
    proc = subprocess.run(  # nosec B603  # noqa: S603
        [sys.executable, "-I", str(REPO / "install.py"), str(project), "--no-gitignore"],
        capture_output=True, text=True, env=env, cwd=str(project.parent), check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError("install.py failed: " + proc.stderr.strip()[-300:])
    return load_installed(project)


def as_rules(perms):
    return list(BASE_RULES) + [(p["action"], p["resource"], p["effect"]) for p in perms]


# --------------------------------------------------------------------------- reporting
def status(got, want, base_dep, assumes):
    if got != want:
        return "FAIL"
    rank = {"source": 0, "docs": 0, "unverified": 1, "unresolved": 2}
    names = tuple(assumes) + (("BASE",) if base_dep else ())
    worst = max((rank[SUPPORT[a][0]] for a in names), default=0)
    return ("PASS", "UNVERIFIED", "UNRESOLVED")[worst]


def check_evidence(directory: Path | None):
    lines, bad = [], 0
    if directory is None or not directory.is_dir():
        return ["evidence directory not found: citations NOT re-verified in this run (digests below are as recorded by M0)"], 0
    for name, url, digest in EVIDENCE:
        path = directory / name
        if not path.is_file():
            lines.append(f"  MISSING  {name}")
            bad += 1
            continue
        got = hashlib.sha256(path.read_bytes()).hexdigest()
        ok = got == digest
        bad += 0 if ok else 1
        lines.append(f"  {'OK     ' if ok else 'MISMATCH'}  {digest}  {url}")
    return lines, bad


def structure_checks(default_perms, overlay_perms, overlay):
    errors = []
    kit = json.loads("\n".join(
        line for line in (REPO / "kit" / "opencode.jsonc").read_text(encoding="utf-8").splitlines()
        if not line.lstrip().startswith("//")))["permissions"]
    if default_perms != kit:
        errors.append("default install: permissions differ from kit/opencode.jsonc")
    if overlay_perms != kit + overlay["permissions"]:
        errors.append("overlay install: overlay rules are not appended last, in order")
    shell = [(i, p) for i, p in enumerate(default_perms) if p["action"] == "shell"]
    reads = [i for i, p in shell if p["effect"] == "allow" and p["resource"].startswith("gh ")]
    first_read, last_read = min(reads), max(reads)
    for i, p in enumerate(default_perms):
        if p["effect"] == "deny" and p["action"] == "shell" and any(t in p["resource"] for t in ("gh", "issue.sh", "issue.py")):
            if p["resource"] == "gh *":
                if i > first_read:
                    errors.append("`gh *` deny must precede the read allows")
            elif i < last_read:
                errors.append(f"composite deny {p['resource']!r} must follow the read allows")
    for pat in (".opencode/issue-tracking/*",):
        if not any(p["action"] == "edit" and p["resource"] == pat and p["effect"] == "deny" for p in default_perms):
            errors.append(f"missing edit deny {pat}")
    return errors


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--evidence", type=Path, default=REPO.parent / "run" / "M0",
                    help="saved M0 artifacts (default: ../run/M0 beside the clone)")
    ap.add_argument("--strict", action="store_true", help="exit 1 when any row is UNVERIFIED or UNRESOLVED")
    args = ap.parse_args()

    print("permissions matrix: APPROXIMATION of the OpenCode matcher, not live behaviour.")
    print(f"target: OpenCode {TAG} (change M0-1). Plan A2 text said v2.4.5; superseded.")
    print("A5.2 (harmless live commands in a real session) STILL BLOCKS MERGE.")
    ev_lines, ev_bad = check_evidence(args.evidence)
    print("evidence:")
    print("\n".join(ev_lines))

    overlay = {"permissions": [
        {"action": "shell", "resource": "*", "effect": "allow"},
        {"action": "edit", "resource": "*", "effect": "allow"},
    ]}
    env = {"PATH": os.environ.get("PATH", ""), "HOME": "/nonexistent", "PYTHONDONTWRITEBYTECODE": "1",
           "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1"}
    with tempfile.TemporaryDirectory(prefix="perm-check-") as tmp:
        root = Path(tmp)
        try:
            default_perms = install(root / "default", None, env)
            overlay_perms = install(root / "overlay", overlay, env)
        except (RuntimeError, OSError, ValueError) as exc:
            print("ERROR:", exc)
            return 2
    try:
        errors = structure_checks(default_perms, overlay_perms, overlay)
    except (OSError, ValueError, KeyError) as exc:
        errors = [f"structure check could not run: {exc}"]
    variants = {"default": as_rules(default_perms), "overlay": as_rules(overlay_perms)}

    counts = {"PASS": 0, "UNVERIFIED": 0, "UNRESOLVED": 0, "FAIL": 0}
    for row in build_rows():
        for name, rules in variants.items():
            want = row.default if name == "default" else row.overlay
            if row.kind == "LIVE":
                got, base_dep = "?", False
            else:
                got, base_dep = outcome(rules, row, whole=(row.kind == "W"))
            st = status(got, want, base_dep, row.assumes)
            counts[st] += 1
            label = {"W": "whole", "S": "split", "GAP": "split", "E": "path", "X": "action", "LIVE": "live"}[row.kind]
            print(f"{st:10} {row.id:20} {name:8} {label:5} want={want:12} got={got:12} {row.note}")
    for err in errors:
        counts["FAIL"] += 1
        print(f"FAIL       structure: {err}")
    counts["FAIL"] += ev_bad
    print("assumptions:")
    for key, (support, where) in SUPPORT.items():
        print(f"  {key:9} {support:11} {where}")
    print("summary: " + " ".join(f"{k}={v}" for k, v in counts.items()))
    fail = counts["FAIL"] > 0 or (args.strict and (counts["UNVERIFIED"] or counts["UNRESOLVED"]))
    print("RESULT:", "FAIL" if fail else "OK (unverified and unresolved rows are NOT passes; A5.2 blocks merge)")
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())
