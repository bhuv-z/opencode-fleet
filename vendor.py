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
# Adapted, not picked (UPDATE.md, "Three ways in", item 3). These kit folders
# are fleet-owned adaptations and must stay out of every pick list: a refresh
# removes each pick destination first, which would overwrite the adaptation.
# - issue-tracking: adapted from the two mstack skills pinned above,
#   `setup-matt-pocock-skills/issue-tracker-github.md` and `to-tickets`; the
#   lifecycle, actor labels and script are new (footer in its SKILL.md).
# - interrogate, show-me-your-work, create-verification-skill: adapted from
#   backnotprop/pstack; see the note at PSTACK_SKILL_PICKS.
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
    "principle-explain-the-number",
    "principle-fix-root-causes",
    "principle-guard-the-context-window",
    "principle-laziness-protocol",
    "principle-make-operations-idempotent",
    "principle-migrate-callers-then-delete-legacy-apis",
    "principle-minimize-reader-load",
    "principle-model-the-domain",
    "principle-never-block-on-the-human",
    "principle-outcome-oriented-execution",
    "principle-prove-it-works",
    "principle-redesign-from-first-principles",
    "principle-separate-before-serializing-shared-state",
    "principle-sequence-verifiable-units",
    "principle-subtract-before-you-add",
    "principle-test-behavior-not-implementation",
    "principle-type-system-discipline",
    "benchmark-checklist",
    "blast-radius",
    "unslop",
]

# pstack skills copied as whole skill folders, like the mstack picks.
# interrogate, show-me-your-work and create-verification-skill are not here: the kit
# keeps adapted copies of them, which this script must not overwrite.
PSTACK_SKILL_PICKS = {
    name: f"skills/{name}"
    for name in [
        "correct",
        "create-formal-verification-skill",
        "how",
        "technical-writing",
        "typescript-best-practices",
        "why",
    ]
}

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


def vendor_folders(label: str, repo: str, sha: str, picks: dict[str, str]) -> None:
    paths = tree(repo, sha)
    for name, src in picks.items():
        dest = SKILLS / name
        if dest.exists():
            shutil.rmtree(dest)
        files = [p for p in paths if p.startswith(src + "/")]
        if not any(p.endswith("/SKILL.md") for p in files):
            sys.exit(f"{src} has no SKILL.md at {sha}")
        for p in files:
            rel = Path(p).relative_to(src)
            if rel.parts[0] in SKIP_PARTS:
                continue
            out = dest / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(raw(repo, sha, p))
        (dest / "LICENSE").write_bytes(raw(repo, sha, "LICENSE"))
        print(f"{label:<7} {name}: {len(files)} files")


def vendor_pstack() -> None:
    dest = SKILLS / "principles" / "reference"
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    for name in PSTACK_PICKS:
        text = raw(PSTACK_REPO, PSTACK_SHA, f"skills/{name}/SKILL.md").decode()
        # As reference files they are read on demand; the skill flag is meaningless here.
        text = text.replace("disable-model-invocation: true\n", "")
        (dest / f"{name.removeprefix('principle-')}.md").write_text(text, encoding="utf-8", newline="\n")
    (SKILLS / "principles" / "LICENSE-pstack").write_bytes(raw(PSTACK_REPO, PSTACK_SHA, "LICENSE"))
    print(f"pstack  {len(PSTACK_PICKS)} files -> principles/reference/")


if __name__ == "__main__":
    vendor_folders("mstack", MSTACK_REPO, MSTACK_SHA, MSTACK_PICKS)
    vendor_folders("pstack", PSTACK_REPO, PSTACK_SHA, PSTACK_SKILL_PICKS)
    vendor_pstack()
