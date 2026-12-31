#!/usr/bin/env bash
set -eu
python3 - "$@" <<'PY'
import json
import re
import sys
from datetime import date
from pathlib import Path

if len(sys.argv) != 2 or not re.fullmatch(r"[a-z0-9-]{1,64}", sys.argv[1]):
    sys.exit("usage: history.sh <scope>")

store = Path(".opencode/harness")
if store.is_symlink() or store.parent.is_symlink():
    sys.exit("refusing linked history")

groups = {}
today = date.today()
for path in store.glob("*.json"):
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 8192:
            continue
        record = json.loads(path.read_text(encoding="utf-8"))
        if record["approved"] is not True or record["scope"] != sys.argv[1]:
            continue
        when = date.fromisoformat(record["date"])
        if not 0 <= (today - when).days <= 90:
            continue
        lesson = record["lesson"]
        key, result, text = lesson["key"], lesson["result"], lesson["text"]
        packet = record["packet"]
        if not re.fullmatch(r"[a-z0-9-]{1,64}", key):
            continue
        if not re.fullmatch(r"[\w-]{1,128}\.packet\.md", packet):
            continue
        if result not in ("helped", "failed") or not isinstance(text, str) or not 1 <= len(text) <= 300:
            continue
        groups.setdefault(key, []).append((when, result == "failed", packet, text))
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        continue

ranked = []
for key, observations in groups.items():
    when, failed, packet, text = max(observations)
    losses = sum(row[1] for row in observations)
    wins = len(observations) - losses
    if not failed and wins > losses:
        ranked.append((wins - losses, when, key, wins, losses, packet, text))

for score, when, key, wins, losses, packet, text in sorted(ranked, reverse=True)[:3]:
    print(json.dumps(dict(key=key, helped=wins, failed=losses, date=str(when), packet=packet, text=text)))
PY
