#!/usr/bin/env python3
"""Install or update the opencode-fleet kit in a project.

    python3 install.py <project-dir> [--dry-run] [--no-gitignore]

Kit-owned files are replaced on every run. Project-owned files are created
only when missing and never overwritten. Writes only inside <project-dir>.
Standard library only.

A Python project (one with pyproject.toml) is moved to Python 3.13 or newer
first: requires-python, tool targets and .python-version are raised, then
`uv lock` re-resolves. If that cannot be done safely, nothing is written.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

KIT_REPO = Path(__file__).resolve().parent
KIT = KIT_REPO / "kit"
TEMPLATES = KIT_REPO / "templates"

BEGIN = "<!-- fleet:begin"
END = "<!-- fleet:end -->"
OLD_CORE_HEADINGS = (
    "## Agent Roles and Delegation",
    "## Skills",
    "## Agent-to-agent communication (Caveman)",
    "## Security (top priority)",
)
GITIGNORE_BLOCK = """# fleet:begin (opencode-fleet: track the kit, ignore plans and caches)
.opencode/*
!.opencode/agents/
!.opencode/skills/
!.opencode/opencode.jsonc
!.opencode/opencode.project.jsonc
!.opencode/fleet.lock
# fleet:end
"""

PY_MIN = (3, 13)
PY_FLOOR = f"{PY_MIN[0]}.{PY_MIN[1]}"
VERSION_SPEC = re.compile(r"[\s\d.<>=~^*,!]+")
SPEC_CLAUSE = re.compile(r"(>=|<=|==|~=|!=|>|<|\^)?\s*(\d+)(?:\.(\d+))?((?:\.[\d*]+)*)")
# Modules removed from the standard library in 3.13 (PEP 594, lib2to3).
REMOVED_STDLIB = re.compile(
    r"^\s*(?:import|from)\s+(aifc|audioop|cgi|cgitb|chunk|crypt|imghdr|mailcap|msilib|nis|nntplib"
    r"|ossaudiodev|pipes|sndhdr|spwd|sunau|telnetlib|uu|xdrlib|lib2to3)\b",
    re.MULTILINE,
)
OLD_PY_MENTION = re.compile(r"(?i)(python|py)[\s:=\-_\"'v]*3\.([0-9]|1[0-2])(?![0-9])")
SKIP_DIRS = {"node_modules", "__pycache__", "venv", "site-packages", "build", "dist"}


def bump_spec(spec: str) -> str | None:
    """Raise a Python version specifier to the 3.13 floor.

    Returns the spec unchanged when it already allows only 3.13+, the raised
    spec when only its lower bound is too old, or None when it cannot be raised
    safely (an upper bound or exact pin below 3.13).
    """
    if not VERSION_SPEC.fullmatch(spec):
        return spec  # not a version specifier; leave it alone
    sep = ", " if ", " in spec else ","
    out: list[str] = []
    has_lower = changed = False
    for clause in (c.strip() for c in spec.split(",")):
        if not clause:
            continue
        m = SPEC_CLAUSE.fullmatch(clause)
        if not m:
            return None
        op = m.group(1) or "=="
        ver = (int(m.group(2)), int(m.group(3) or 0))
        too_old = ver < PY_MIN
        if op in (">=", ">", "^", "~="):
            has_lower = True
            if op == "~=" and m.group(4) and too_old:
                return None  # ~=3.12.1 caps below 3.13
            changed = changed or too_old
            out.append(("^" if op == "^" else ">=") + PY_FLOOR if too_old else clause)
        elif op == "<":
            if ver <= PY_MIN:
                return None
            out.append(clause)
        elif op == "<=":
            if too_old:
                return None
            out.append(clause)
        elif op == "!=":
            out.append(clause)
        else:  # ==
            if too_old:
                return None
            has_lower = True
            out.append(clause)
    if not has_lower:
        out.insert(0, ">=" + PY_FLOOR)
        changed = True
    return sep.join(out) if changed else spec


def upgrade_pyproject(text: str) -> tuple[str, list[str]]:
    """Raise the Python floor in pyproject.toml text. Returns (new text, problems)."""
    out: list[str] = []
    problems: list[str] = []
    for line in text.splitlines(keepends=True):
        m = re.match(r"""(\s*(?:requires-python|python)\s*=\s*)(["'])(.*?)\2""", line)
        if m:
            spec = bump_spec(m.group(3))
            if spec is None:
                problems.append(f"pyproject.toml: {line.strip()}")
            elif spec != m.group(3):
                line = line[: m.start(3)] + spec + line[m.end(3) :]
        elif re.match(r"\s*target-version\s*=", line):  # ruff (string) or black (list)
            if any(int(x) < PY_MIN[1] for x in re.findall(r"py3(\d+)", line)):
                if "[" in line:
                    line = re.sub(r"\[.*\]", f'["py3{PY_MIN[1]}"]', line, count=1)
                else:
                    line = re.sub(r"py3\d+", f"py3{PY_MIN[1]}", line, count=1)
        else:
            m = re.match(r"""(\s*(?:python_version|pythonVersion)\s*=\s*)(["'])3\.(\d+)\2""", line)
            if m and int(m.group(3)) < PY_MIN[1]:  # mypy, pyright
                line = line[: m.start(2)] + f'"{PY_FLOOR}"' + line[m.end() :]
        out.append(line)
    return "".join(out), problems


def strip_jsonc(text: str) -> str:
    """Remove // and /* */ comments and trailing commas outside strings."""
    out: list[str] = []
    i, n, in_str = 0, len(text), False
    while i < n:
        c = text[i]
        if in_str:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2
                continue
            if c == '"':
                in_str = False
            i += 1
            continue
        if c == '"':
            in_str = True
            out.append(c)
            i += 1
        elif text.startswith("//", i):
            while i < n and text[i] != "\n":
                i += 1
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = n if end == -1 else end + 2
        elif c == ",":
            j = i + 1
            while j < n and text[j] in " \t\r\n":
                j += 1
            if j < n and text[j] in "}]":
                i += 1  # trailing comma
            else:
                out.append(c)
                i += 1
        else:
            out.append(c)
            i += 1
    return "".join(out)


def load_jsonc(path: Path) -> Any:
    return json.loads(strip_jsonc(path.read_text(encoding="utf-8")))


def merge(base: Any, over: Any) -> Any:
    """Dicts merge recursively; lists append (so project rules come last and win)."""
    if isinstance(base, dict) and isinstance(over, dict):
        out = dict(base)
        for k, v in over.items():
            out[k] = merge(base[k], v) if k in base else v
        return out
    if isinstance(base, list) and isinstance(over, list):
        return base + over
    return over


class Installer:
    def __init__(self, project: Path, dry_run: bool) -> None:
        self.project = project
        self.dry = dry_run
        self.oc = project / ".opencode"
        self.notes: list[str] = []

    def inside(self, path: Path) -> Path:
        resolved = path.resolve()
        if resolved != self.project and self.project not in resolved.parents:
            sys.exit(f"refusing to write outside the project: {path}")
        return path

    def act(self, msg: str) -> bool:
        print(("would " if self.dry else "") + msg)
        return not self.dry

    def write(self, path: Path, text: str) -> None:
        path = self.inside(path)
        if path.exists() and path.read_text(encoding="utf-8") == text:
            return
        if self.act(f"write {path.relative_to(self.project)}"):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

    def copy_tree(self, src: Path, dest: Path) -> None:
        dest = self.inside(dest)
        if dest.exists():
            same = sorted(p.relative_to(src) for p in src.rglob("*")) == sorted(
                p.relative_to(dest) for p in dest.rglob("*")
            ) and all(
                (dest / p.relative_to(src)).read_bytes() == p.read_bytes()
                for p in src.rglob("*")
                if p.is_file()
            )
            if same:
                return
        if self.act(f"replace {dest.relative_to(self.project)}/"):
            if dest.exists():
                shutil.rmtree(dest)
            shutil.copytree(src, dest)

    def remove(self, path: Path) -> None:
        path = self.inside(path)
        if path.exists() and self.act(f"remove {path.relative_to(self.project)} (dropped from kit)"):
            shutil.rmtree(path) if path.is_dir() else path.unlink()

    def python_upgrade(self) -> None:
        """Move a Python project to 3.13+. Exits before any write if that is not safe."""
        pyproject = self.project / "pyproject.toml"
        if not pyproject.exists():
            return
        old_text = pyproject.read_text(encoding="utf-8")
        new_text, problems = upgrade_pyproject(old_text)
        if problems:
            sys.exit(
                f"cannot raise this project to Python {PY_FLOOR}+ automatically. Fix these by hand, "
                "then rerun install.py:\n  " + "\n  ".join(problems)
            )
        pv = self.project / ".python-version"
        pv_old = pv.read_text(encoding="utf-8") if pv.exists() else None
        pv_new = pv_old
        if pv_old is None:
            # Without a pin uv builds on the newest Python it finds, which many
            # packages do not support yet; pin the floor version instead.
            pv_new = PY_FLOOR + "\n"
        else:
            m = re.match(r"\s*3\.(\d+)", pv_old)
            if m and int(m.group(1)) < PY_MIN[1]:
                pv_new = PY_FLOOR + "\n"
        if new_text == old_text and pv_new == pv_old:
            self.scan_python()
            return

        self.write(pyproject, new_text)
        if pv_new is not None and pv_new != pv_old:
            self.write(pv, pv_new)
        if (self.project / "uv.lock").exists() and self.act(f"run `uv lock` for Python {PY_FLOOR}+"):
            uv = shutil.which("uv")
            result = (
                subprocess.run([uv, "lock"], check=False, cwd=self.project, capture_output=True, text=True)
                if uv
                else None
            )
            if result is None or result.returncode != 0:
                pyproject.write_text(old_text, encoding="utf-8")
                if pv_old is not None:
                    pv.write_text(pv_old, encoding="utf-8")
                elif pv.exists():
                    pv.unlink()
                detail = "uv not found on PATH" if result is None else result.stderr.strip()[-2000:]
                sys.exit(
                    f"`uv lock` failed after raising the project to Python {PY_FLOOR}; "
                    f"pyproject.toml and .python-version restored, nothing else written.\n{detail}"
                )
        self.notes.append(
            f"Python floor raised to {PY_FLOOR}. uv rebuilds .venv on {PY_FLOOR} at the next `uv run`; "
            "run the project's checks and fix new findings (ruff/mypy now target the new version)."
        )
        self.scan_python()

    def scan_python(self) -> None:
        """Report files the installer cannot convert safely: build/CI/docs and removed stdlib imports."""
        old_mentions: list[str] = []
        removed: list[str] = []
        for root, dirs, files in os.walk(self.project):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d not in SKIP_DIRS]
            rel_root = Path(root).relative_to(self.project)
            for name in files:
                rel = rel_root / name
                low = name.lower()
                path = Path(root) / name
                if low.endswith(".py"):
                    try:
                        hit = REMOVED_STDLIB.search(path.read_text(encoding="utf-8", errors="ignore"))
                    except OSError:
                        continue
                    if hit:
                        removed.append(f"{rel} ({hit.group(1)})")
                elif (
                    low.startswith("dockerfile")
                    or low in {"runtime.txt", "tox.ini", "setup.cfg", ".tool-versions", "noxfile.py"}
                    or (rel_root == Path(".") and low.startswith("readme"))
                ):
                    try:
                        if OLD_PY_MENTION.search(path.read_text(encoding="utf-8", errors="ignore")):
                            old_mentions.append(str(rel))
                    except OSError:
                        continue
        workflows = self.project / ".github" / "workflows"
        if workflows.is_dir():
            for path in workflows.glob("*.y*ml"):
                if OLD_PY_MENTION.search(path.read_text(encoding="utf-8", errors="ignore")):
                    old_mentions.append(str(path.relative_to(self.project)))
        if old_mentions:
            self.notes.append(
                f"these files still name a Python older than {PY_FLOOR}; update them by hand: "
                + ", ".join(sorted(set(old_mentions)))
            )
        if removed:
            self.notes.append(
                f"these modules were removed from the standard library in {PY_FLOOR}; replace them: "
                + ", ".join(removed)
            )

    def run(self, gitignore: bool) -> None:
        self.python_upgrade()
        lock_path = self.oc / "fleet.lock"
        old = json.loads(lock_path.read_text()) if lock_path.exists() else {"agents": [], "skills": []}

        agents = sorted(p.name for p in (KIT / "agents").glob("*.md"))
        skills = sorted(p.name for p in (KIT / "skills").iterdir() if p.is_dir())
        for name in agents:
            self.write(self.oc / "agents" / name, (KIT / "agents" / name).read_text(encoding="utf-8"))
        for name in skills:
            self.copy_tree(KIT / "skills" / name, self.oc / "skills" / name)
        for name in set(old.get("agents", [])) - set(agents):
            self.remove(self.oc / "agents" / name)
        for name in set(old.get("skills", [])) - set(skills):
            self.remove(self.oc / "skills" / name)

        pt = self.oc / "skills" / "project-tools" / "SKILL.md"
        if not pt.exists():
            self.write(pt, (TEMPLATES / "project-tools" / "SKILL.md").read_text(encoding="utf-8"))
            self.notes.append("project-tools created from the template: run fleet-setup to fill it in.")

        config = load_jsonc(KIT / "opencode.jsonc")
        overlay = self.oc / "opencode.project.jsonc"
        if overlay.exists():
            config = merge(config, load_jsonc(overlay))
        header = (
            "// Generated by opencode-fleet install.py. Do not edit: changes are replaced on update.\n"
            "// Put project-specific config in .opencode/opencode.project.jsonc and rerun install.py.\n"
        )
        self.write(self.oc / "opencode.jsonc", header + json.dumps(config, indent=2) + "\n")

        self.agents_md()
        if gitignore:
            self.gitignore()

        lock = {"kit_commit": kit_commit(), "agents": agents, "skills": skills}
        self.write(lock_path, json.dumps(lock, indent=2) + "\n")

    def agents_md(self) -> None:
        path = self.project / "AGENTS.md"
        block = (KIT / "AGENTS.core.md").read_text(encoding="utf-8")
        if not path.exists():
            self.write(path, "# AGENTS.md\n\n" + block + "\n## Project\n\n<!-- fleet-setup fills this in. -->\n")
            return
        text = path.read_text(encoding="utf-8")
        if BEGIN in text and END in text:
            a = text.index(BEGIN)
            b = text.index(END) + len(END) + 1
            new = text[:a] + block + text[b:]
        else:
            lines = text.splitlines(keepends=True)
            head = lines[0] if lines and lines[0].startswith("# ") else ""
            rest = "".join(lines[1:]) if head else text
            new = (head + "\n" if head else "") + block + "\n" + rest.lstrip("\n")
        outside = new.replace(new[new.index(BEGIN) : new.index(END)], "")
        dupes = [h for h in OLD_CORE_HEADINGS if h in outside]
        if dupes:
            self.notes.append(
                "AGENTS.md still has kit sections outside the fleet markers; delete them by hand: "
                + ", ".join(dupes)
            )
        self.write(path, new)

    def gitignore(self) -> None:
        path = self.project / ".gitignore"
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        if "# fleet:begin" in text:
            a = text.index("# fleet:begin")
            b = text.index("# fleet:end") + len("# fleet:end\n")
            new = text[:a] + GITIGNORE_BLOCK + text[b:]
        else:
            new = text + ("" if text.endswith("\n") or not text else "\n") + GITIGNORE_BLOCK
        self.write(path, new)


def kit_commit() -> str:
    try:
        out = subprocess.run(
            ["git", "-C", str(KIT_REPO), "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, check=True,
        )
        return out.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project", type=Path)
    ap.add_argument("--dry-run", action="store_true", help="print what would change; write nothing")
    ap.add_argument("--no-gitignore", action="store_true", help="leave .gitignore alone")
    args = ap.parse_args()

    project = args.project.resolve()
    if not project.is_dir():
        sys.exit(f"not a directory: {project}")
    if project == KIT_REPO or KIT_REPO in project.parents:
        sys.exit("refusing to install into the kit repository itself")

    inst = Installer(project, args.dry_run)
    inst.run(gitignore=not args.no_gitignore)
    for note in inst.notes:
        print("NOTE:", note)
    print("done (dry run)" if args.dry_run else "done: run `opencode reload`, then `@fleet-setup` in a new session")


if __name__ == "__main__":
    main()
