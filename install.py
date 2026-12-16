#!/usr/bin/env python3
"""Install or update the opencode-fleet kit in a project.

    python3 install.py <project-dir> [--dry-run] [--no-gitignore]

Kit-owned files are replaced on every run. Project-owned files are created
only when missing and never overwritten. Writes only inside <project-dir>.
Standard library only.
"""

from __future__ import annotations

import argparse
import json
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

    def run(self, gitignore: bool) -> None:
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
