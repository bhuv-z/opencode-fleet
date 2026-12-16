#!/usr/bin/env python3
"""Fetch third-party skills into kit/skills at pinned commits.

Run after changing a pin below, then review the diff before committing.
Standard library only.
"""

from __future__ import annotations

import json
import shutil
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SKILLS = ROOT / "kit" / "skills"

# mattpocock/skills ("mstack"): MIT. Each pick is copied as a whole skill folder.
MSTACK_REPO = "mattpocock/skills"
MSTACK_SHA = "4cf254eb8ad1036500595515332f8b3030c25cce"
MSTACK_PICKS = {
    "grill-me": "skills/productivity/grill-me",
    "grilling": "skills/productivity/grilling",
    "handoff": "skills/productivity/handoff",
    "writing-for-agents": "skills/productivity/writing-for-agents",
    "research": "skills/engineering/research",
    "tdd": "skills/engineering/tdd",
    "codebase-design": "skills/engineering/codebase-design",
    "diagnosing-bugs": "skills/engineering/diagnosing-bugs",
    "code-review": "skills/engineering/code-review",
    "pr": "skills/engineering/pr",
    "retro": "skills/engineering/retro",
}

# backnotprop/pstack: MIT. Picks become reference files inside the "principles" skill.
PSTACK_REPO = "backnotprop/pstack"
PSTACK_SHA = "6bece8d512647b86e9767a82d5ce79814c8fcd32"
PSTACK_PICKS = [
    "principle-attack-the-premise",
    "principle-boundary-discipline",
    "principle-build-the-lever",
    "principle-encode-lessons-in-structure",
    "principle-fix-root-causes",
    "principle-make-operations-idempotent",
    "principle-migrate-callers-then-delete-legacy-apis",
    "principle-never-block-on-the-human",
    "principle-outcome-oriented-execution",
    "principle-prove-it-works",
    "principle-redesign-from-first-principles",
    "principle-separate-before-serializing-shared-state",
    "principle-sequence-verifiable-units",
    "principle-subtract-before-you-add",
    "principle-test-behavior-not-implementation",
    "principle-type-system-discipline",
    "blast-radius",
    "unslop",
]

# Files inside a skill folder that only matter to other harnesses.
SKIP_PARTS = {"agents"}  # agents/openai.yaml is Codex metadata


def fetch(url: str) -> bytes:
    # URLs are built only from the constants above; still refuse anything but https.
    if not url.startswith(("https://api.github.com/", "https://raw.githubusercontent.com/")):
        raise ValueError(f"refusing non-GitHub URL: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "opencode-fleet-vendor"})
    # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read()


def tree(repo: str, sha: str) -> list[str]:
    data = json.loads(fetch(f"https://api.github.com/repos/{repo}/git/trees/{sha}?recursive=1"))
    if data.get("truncated"):
        sys.exit(f"tree for {repo}@{sha} is truncated")
    return [e["path"] for e in data["tree"] if e["type"] == "blob"]


def raw(repo: str, sha: str, path: str) -> bytes:
    return fetch(f"https://raw.githubusercontent.com/{repo}/{sha}/{path}")


def vendor_mstack() -> None:
    paths = tree(MSTACK_REPO, MSTACK_SHA)
    for name, src in MSTACK_PICKS.items():
        dest = SKILLS / name
        if dest.exists():
            shutil.rmtree(dest)
        files = [p for p in paths if p.startswith(src + "/")]
        if not any(p.endswith("/SKILL.md") for p in files):
            sys.exit(f"{src} has no SKILL.md at {MSTACK_SHA}")
        for p in files:
            rel = Path(p).relative_to(src)
            if rel.parts[0] in SKIP_PARTS:
                continue
            out = dest / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(raw(MSTACK_REPO, MSTACK_SHA, p))
        (dest / "LICENSE").write_bytes(raw(MSTACK_REPO, MSTACK_SHA, "LICENSE"))
        print(f"mstack  {name}: {len(files)} files")


def vendor_pstack() -> None:
    dest = SKILLS / "principles" / "reference"
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    for name in PSTACK_PICKS:
        text = raw(PSTACK_REPO, PSTACK_SHA, f"skills/{name}/SKILL.md").decode()
        # As reference files they are read on demand; the skill flag is meaningless here.
        text = text.replace("disable-model-invocation: true\n", "")
        (dest / f"{name.removeprefix('principle-')}.md").write_text(text)
    (SKILLS / "principles" / "LICENSE-pstack").write_bytes(raw(PSTACK_REPO, PSTACK_SHA, "LICENSE"))
    print(f"pstack  {len(PSTACK_PICKS)} files -> principles/reference/")


if __name__ == "__main__":
    vendor_mstack()
    vendor_pstack()
