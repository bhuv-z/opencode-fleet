#!/usr/bin/env python3
"""Step V1: offline fixture-repeatability check for vendor.py.

Runs the vendor.py logic twice against a disposable copy of the kit
(work/kit/), serving urllib.request.urlopen from local fixtures that are
copies of the current vendored bytes under kit/skills. An exact allowlist
of fixture URLs is derived from the vendor.py constants and the current
kit; any other URL fails the run.

Checks (plan step V1; Round 2 decision 8):

1. Adaptation destinations (issue-tracking, interrogate,
   show-me-your-work, create-verification-skill) are absent from every
   pick list.
2. The disposable kit copy is byte-identical to the clone kit.
3. Both runs of the vendor logic exit 0.
4. After each run, kit/skills is byte-identical to the original
   (issue-tracking included), and the two runs match each other.
5. The report states this is fixture repeatability, not upstream
   verification.

Limit: the fixtures are derived from the current kit bytes, so this
proves repeatability under fixtures only. The upstream LICENSE, the true
source paths at the pinned commits, and the pin provenance stay
unverified (plan A4). Never report this as upstream verification.

Offline: the worker patches urllib.request.urlopen before any vendor code
runs and blocks socket creation as a second layer. Run this check through
tests/issue-tracking/isolate.sh (namespace isolation) only.

Usage:

  python3 tests/issue-tracking/vendor_offline.py [--clone DIR] [--work DIR]
  python3 tests/issue-tracking/vendor_offline.py --demo-reject \
          [--clone DIR] [--work DIR]

--clone  repo root holding vendor.py and kit/ (default: two levels up
         from this script).
--work   scratch dir for the disposable kit, fixtures and logs
         (default: <clone>/../run/V1). The paths this check owns under
         work (kit/, fixtures/, hashes/, run-*/, negative-control/,
         manifest.json, report.txt) are removed and recreated each run;
         anything else (for example launcher logs) is left alone.
--demo-reject
         Evidence demo, not part of the pass criteria: run the worker
         against a doctored manifest with one fixture URL removed and
         require the worker to reject the missing URL with exit 4.
         Exits 0 only when the rejection happened.

Exit codes: 0 pass (or demo rejection observed), 1 check failure,
2 setup error. Worker exits: 0 ok, 4 unexpected URL, other nonzero on
vendor error.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import socket
import stat
import subprocess
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

# Never write __pycache__ into the clone.
sys.dont_write_bytecode = True

# UPDATE.md "Three ways in" item 3: fleet-owned adaptations. They must
# never be pick destinations, and a vendor refresh must not touch them.
PROTECTED_DESTS = (
    "issue-tracking",
    "interrogate",
    "show-me-your-work",
    "create-verification-skill",
)

# Paths this check owns under --work; recreated on every run.
OWNED = (
    "kit",
    "fixtures",
    "hashes",
    "run-1",
    "run-2",
    "negative-control",
    "manifest.json",
    "report.txt",
)

API_TREE_URL = "https://api.github.com/repos/{repo}/git/trees/{sha}?recursive=1"
RAW_URL = "https://raw.githubusercontent.com/{repo}/{sha}/{path}"

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_SETUP = 2
EXIT_UNEXPECTED_URL = 4


class Fail(Exception):
    """A check failed; the message is reported verbatim."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_vendor(clone: Path):
    """Import the clone's vendor.py without running its __main__ block."""
    spec = importlib.util.spec_from_file_location(
        "fleet_vendor_under_test", clone / "vendor.py")
    if spec is None or spec.loader is None:
        raise Fail(f"cannot load vendor.py from {clone}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def hash_tree(root: Path) -> dict[str, str]:
    """Map every entry under root to relpath -> content digest.

    Regular files hash by bytes; symlinks record their target string;
    directories record 'dir'; anything else records its mode, so drift in
    any of these fails the comparison. Unreadable folders raise.
    """
    out: dict[str, str] = {}
    if not root.exists():
        return out

    def record(p: Path) -> None:
        st = os.lstat(p)
        rel = p.relative_to(root).as_posix()
        if stat.S_ISLNK(st.st_mode):
            out[rel] = "symlink:" + os.readlink(p)
        elif stat.S_ISREG(st.st_mode):
            out[rel] = "file:" + sha256_bytes(p.read_bytes())
        elif stat.S_ISDIR(st.st_mode):
            out[rel] = "dir"
        else:
            out[rel] = "other:" + stat.filemode(st.st_mode)

    def on_error(err: OSError) -> None:
        raise err

    for dirpath, dirnames, filenames in os.walk(
            root, followlinks=False, onerror=on_error):
        d = Path(dirpath)
        for name in sorted(dirnames) + sorted(filenames):
            record(d / name)
    return out


def tree_digest(hashes: dict[str, str]) -> str:
    """One digest over the sorted relpath -> digest map, for the report."""
    blob = "\n".join(
        f"{k}\t{v}" for k, v in sorted(hashes.items())).encode("utf-8")
    return sha256_bytes(blob)


def diff_trees(expected: dict[str, str], actual: dict[str, str]) -> list[str]:
    """Paths where two hash maps differ (structure first, then content)."""
    gone = sorted(set(expected) ^ set(actual))
    if gone:
        return gone
    return [k for k in expected if actual.get(k) != expected[k]]


class _Fixtures:
    """The exact URL -> fixture allowlist, built from the current kit."""

    def __init__(self, work: Path) -> None:
        self.work = work
        self.urls: dict[str, str] = {}
        (work / "fixtures").mkdir(parents=True, exist_ok=True)

    def add(self, url: str, fixture_name: str, data: bytes) -> None:
        if url in self.urls:
            if (self.work / self.urls[url]).read_bytes() != data:
                raise Fail(f"fixture conflict for {url}")
            return
        (self.work / "fixtures" / fixture_name).write_bytes(data)
        self.urls[url] = f"fixtures/{fixture_name}"


@dataclass(frozen=True)
class _PickConfig:
    """One vendor.py pick set: label, repo, pinned sha, name -> src map."""

    label: str
    repo: str
    sha: str
    picks: dict[str, str]


def _pick_set(skills: Path, fixtures: _Fixtures,
              cfg: "_PickConfig") -> tuple[list[str], bytes]:
    """Reverse-map one pick set: (tree paths, repo-root LICENSE bytes)."""
    tree_paths: list[str] = []
    licenses: dict[str, bytes] = {}
    for name, src in cfg.picks.items():
        d = skills / name
        if not d.is_dir():
            raise Fail(f"{cfg.label}: pick folder missing: kit/skills/{name}")
        for p in sorted(d.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(d).as_posix()
            if rel == "LICENSE":
                # vendor.py writes the repo-root LICENSE over dest/LICENSE.
                licenses[name] = p.read_bytes()
                continue
            url = RAW_URL.format(repo=cfg.repo, sha=cfg.sha,
                                 path=f"{src}/{rel}")
            tree_paths.append(f"{src}/{rel}")
            fixtures.add(url, f"{cfg.label}-{name}-{rel}".replace("/", "__"),
                         p.read_bytes())
    if len(licenses) != len(cfg.picks):
        missing = sorted(set(cfg.picks) - set(licenses))
        raise Fail(f"{cfg.label}: pick folders without a LICENSE: {missing}")
    variants = {sha256_bytes(b) for b in licenses.values()}
    if len(variants) != 1:
        raise Fail(
            f"{cfg.label}: pick-folder LICENSE bytes differ; vendor.py "
            "writes one repo-root LICENSE to every pick")
    return tree_paths, next(iter(licenses.values()))


def _tree_json(sha: str, paths: list[str]) -> bytes:
    tree = [{"path": p, "type": "blob"} for p in sorted(paths)]
    return json.dumps(
        {"sha": sha, "truncated": False, "tree": tree}).encode("utf-8")


def build_fixtures(clone: Path, work: Path, v) -> dict[str, str]:
    """Build the exact URL -> fixture allowlist; write manifest.json."""
    skills = clone / "kit" / "skills"
    fixtures = _Fixtures(work)

    mstack_cfg = _PickConfig("mstack", v.MSTACK_REPO, v.MSTACK_SHA,
                             v.MSTACK_PICKS)
    pstack_cfg = _PickConfig("pstack-skills", v.PSTACK_REPO, v.PSTACK_SHA,
                             v.PSTACK_SKILL_PICKS)
    mstack_paths, mstack_license = _pick_set(skills, fixtures, mstack_cfg)
    fixtures.add(
        RAW_URL.format(repo=v.MSTACK_REPO, sha=v.MSTACK_SHA, path="LICENSE"),
        "mstack-LICENSE", mstack_license)
    fixtures.add(
        API_TREE_URL.format(repo=v.MSTACK_REPO, sha=v.MSTACK_SHA),
        "tree-mstack.json", _tree_json(v.MSTACK_SHA, mstack_paths))

    pstack_paths, pstack_license = _pick_set(skills, fixtures, pstack_cfg)
    fixtures.add(
        RAW_URL.format(repo=v.PSTACK_REPO, sha=v.PSTACK_SHA, path="LICENSE"),
        "pstack-LICENSE", pstack_license)
    fixtures.add(
        API_TREE_URL.format(repo=v.PSTACK_REPO, sha=v.PSTACK_SHA),
        "tree-pstack.json", _tree_json(v.PSTACK_SHA, pstack_paths))

    # Principle references: vendor_pstack fetches each upstream SKILL.md
    # directly (no tree call) and rewrites it into principles/reference/.
    ref = skills / "principles" / "reference"
    produced: set[str] = set()
    for name in v.PSTACK_PICKS:
        dest_name = name.removeprefix("principle-") + ".md"
        src_file = ref / dest_name
        if not src_file.is_file():
            raise Fail(
                "pstack reference missing: "
                f"kit/skills/principles/reference/{dest_name}")
        url = RAW_URL.format(
            repo=v.PSTACK_REPO, sha=v.PSTACK_SHA,
            path=f"skills/{name}/SKILL.md")
        fixtures.add(url, f"pstack-ref-{dest_name}", src_file.read_bytes())
        produced.add(dest_name)
    extra = sorted(p.name for p in ref.iterdir() if p.name not in produced)
    if extra:
        raise Fail(
            "principles/reference holds files no pick produces; a refresh "
            f"would delete them: {extra}")

    manifest = {
        "clone": str(clone),
        "vendor_py_sha256": sha256_bytes((clone / "vendor.py").read_bytes()),
        "urls": fixtures.urls,
    }
    (work / "manifest.json").write_text(
        json.dumps(manifest, indent=1, sort_keys=True) + "\n",
        encoding="utf-8", newline="\n")
    return fixtures.urls


class _FakeResponse:
    """Minimal stand-in for the urlopen context manager vendor.py uses."""

    def __init__(self, data: bytes) -> None:
        self._data = data

    def read(self, *_args) -> bytes:
        return self._data

    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, *_exc) -> bool:
        return False

    def close(self) -> None:
        pass


def worker_main(clone: Path, work: Path, run_name: str,
                manifest_path: Path) -> int:
    """One run of the vendor logic against work/kit, fully offline."""
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    fixtures = {
        url: (work / rel).read_bytes()
        for url, rel in manifest["urls"].items()
    }
    log_dir = work / run_name
    log_dir.mkdir(parents=True, exist_ok=True)
    urls_log = log_dir / "urls.log"

    v = load_vendor(clone)
    v.SKILLS = work / "kit" / "skills"  # aim at the disposable copy

    def fake_urlopen(req, timeout=None, **kwargs):
        if isinstance(req, urllib.request.Request):
            url, method = req.full_url, req.get_method()
        else:
            url, method = str(req), "GET"
        with urls_log.open("a", encoding="utf-8") as fh:
            fh.write(f"{method} {url}\n")
        if url not in fixtures:
            print(f"UNEXPECTED URL (not in fixture allowlist): {url}",
                  file=sys.stderr)
            raise SystemExit(EXIT_UNEXPECTED_URL)
        return _FakeResponse(fixtures[url])

    urllib.request.urlopen = fake_urlopen

    # Second offline layer: no other code path may open a socket.
    def _blocked_socket(*args, **kwargs):
        raise RuntimeError("socket use is blocked in the vendor_offline "
                           "worker")

    socket.socket = _blocked_socket  # type: ignore[assignment]

    v.vendor_folders("mstack", v.MSTACK_REPO, v.MSTACK_SHA, v.MSTACK_PICKS)
    v.vendor_folders("pstack", v.PSTACK_REPO, v.PSTACK_SHA,
                     v.PSTACK_SKILL_PICKS)
    v.vendor_pstack()
    return EXIT_OK


def spawn_worker(clone: Path, work: Path, run_name: str,
                 manifest_path: Path) -> tuple[int, Path]:
    """Run the worker in a fresh interpreter; log stdout+stderr."""
    log_dir = work / run_name
    log_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable, "-I", str(Path(__file__).resolve()), "--worker",
        "--clone", str(clone), "--work", str(work), "--run", run_name,
        "--manifest", str(manifest_path),
    ]
    env = {
        k: val for k, val in os.environ.items()
        if k not in ("GH_TOKEN", "GITHUB_TOKEN", "GH_CONFIG_DIR", "GH_HOST",
                     "GH_REPO", "GH_ENTERPRISE_TOKEN",
                     "GITHUB_ENTERPRISE_TOKEN")
    }
    out_path = log_dir / "worker.log"
    with out_path.open("wb") as out:
        # cmd is a fixed list: absolute interpreter, this file, and paths
        # this check resolved itself; no shell, no user input reaches it.
        proc = subprocess.run(  # noqa: S603
            cmd, stdout=out, stderr=subprocess.STDOUT, env=env, check=False)
    return proc.returncode, out_path


def demo_reject(clone: Path, work: Path) -> int:
    """Evidence demo: a URL missing from the manifest must exit 4."""
    manifest_path = work / "manifest.json"
    if not manifest_path.is_file():
        print(f"setup error: {manifest_path} missing; run the check first",
              file=sys.stderr)
        return EXIT_SETUP
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    # Drop the mstack tree URL: vendor_folders("mstack") fetches it first,
    # so the rejection happens before any kit write.
    v = load_vendor(clone)
    dropped = API_TREE_URL.format(repo=v.MSTACK_REPO, sha=v.MSTACK_SHA)
    if dropped not in manifest["urls"]:
        print(f"setup error: {dropped} not in the manifest allowlist",
              file=sys.stderr)
        return EXIT_SETUP
    doctored = dict(manifest)
    doctored["urls"] = {
        u: f for u, f in manifest["urls"].items() if u != dropped}
    nc = work / "negative-control"
    nc.mkdir(parents=True, exist_ok=True)
    urls_log = nc / "urls.log"
    if urls_log.exists():
        urls_log.unlink()
    doctored_path = nc / "manifest-doctored.json"
    doctored_path.write_text(
        json.dumps(doctored, indent=1, sort_keys=True) + "\n",
        encoding="utf-8", newline="\n")
    rc, log = spawn_worker(clone, work, "negative-control", doctored_path)
    text = log.read_text(encoding="utf-8", errors="replace")
    ok = (rc == EXIT_UNEXPECTED_URL and "UNEXPECTED URL" in text
          and dropped in text)
    print(f"demo-reject: dropped {dropped}")
    print(f"demo-reject: worker exit {rc} (expected {EXIT_UNEXPECTED_URL}); "
          f"log {log}")
    if ok:
        print("demo-reject: OK — unexpected URL rejected with exit 4")
        return EXIT_OK
    print("demo-reject: FAIL — rejection did not behave as specified",
          file=sys.stderr)
    return EXIT_FAIL


class _Check:
    """Accumulates notes and failures, then writes report.txt."""

    def __init__(self, clone: Path, work: Path) -> None:
        self.clone = clone
        self.work = work
        self.failures: list[str] = []
        self.notes: list[str] = []

    def note(self, text: str) -> None:
        self.notes.append(text)

    def fail(self, text: str) -> None:
        self.failures.append(text)

    def finish(self) -> int:
        verdict = "PASS" if not self.failures else "FAIL"
        lines = [
            "V1 vendor_offline report",
            f"clone: {self.clone}",
            f"work:  {self.work}",
            "vendor.py sha256: "
            f"{sha256_bytes((self.clone / 'vendor.py').read_bytes())}",
            *self.notes,
            *(f"FAILURE: {f}" for f in self.failures),
            f"RESULT: {verdict}",
            "LIMIT: fixture repeatability only. Fixtures are copies of the "
            "current vendored bytes; this is NOT upstream verification. The "
            "upstream LICENSE, the true source paths at the pinned commits "
            "and the pin provenance stay unverified (plan A4).",
        ]
        (self.work / "report.txt").write_text(
            "\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        report = self.work / "report.txt"
        print(f"RESULT: {verdict} (report: {report})")
        print("LIMIT: fixture repeatability, not upstream verification "
              "(plan A4).")
        return EXIT_OK if verdict == "PASS" else EXIT_FAIL


def _clean_work(work: Path) -> None:
    for name in OWNED:
        p = work / name
        if p.is_dir() and not p.is_symlink():
            shutil.rmtree(p)
        elif p.exists() or p.is_symlink():
            p.unlink()
    work.mkdir(parents=True, exist_ok=True)


def _step_protected(v, chk: _Check) -> bool:
    dests = set(v.MSTACK_PICKS) | set(v.PSTACK_SKILL_PICKS)
    dests |= {n.removeprefix("principle-") for n in v.PSTACK_PICKS}
    hit = sorted(dests & set(PROTECTED_DESTS))
    if hit:
        chk.fail(f"protected destination(s) in pick lists: {hit}")
        print(f"[1] protected destinations absent from picks: FAIL {hit}")
        return False
    names = ", ".join(PROTECTED_DESTS)
    print(f"[1] protected destinations absent from picks: OK ({names})")
    return True


def _step_fixtures(clone: Path, work: Path, v, chk: _Check) -> bool:
    try:
        urls = build_fixtures(clone, work, v)
    except Fail as exc:
        chk.fail(f"fixture build: {exc}")
        print(f"[2] fixtures: FAIL {exc}")
        return False
    n_tree = sum(1 for u in urls if u.startswith("https://api.github.com/"))
    chk.note(f"allowlisted URLs: {len(urls)} "
             f"({n_tree} tree, {len(urls) - n_tree} raw)")
    print(f"[2] fixtures built: {len(urls)} allowlisted URLs "
          f"({n_tree} tree, {len(urls) - n_tree} raw), from current kit "
          "bytes")
    return True


def _step_copy(clone: Path, work: Path,
               chk: _Check) -> tuple[dict[str, str], dict[str, str]] | None:
    baseline = hash_tree(clone / "kit" / "skills")
    shutil.copytree(clone / "kit", work / "kit")
    copied = hash_tree(work / "kit" / "skills")
    if copied != baseline:
        chk.fail("disposable kit copy differs from the clone kit")
        print("[3] disposable copy fidelity: FAIL")
        return None
    it_baseline = hash_tree(clone / "kit" / "skills" / "issue-tracking")
    chk.note(f"baseline kit/skills tree digest: {tree_digest(baseline)}")
    chk.note(f"issue-tracking subtree digest: {tree_digest(it_baseline)}")
    print(f"[3] disposable copy fidelity: OK ({len(baseline)} entries, "
          f"digest {tree_digest(baseline)[:16]})")
    return baseline, it_baseline


def _step_runs(clone: Path, work: Path, chk: _Check,
               baseline: dict[str, str],
               it_baseline: dict[str, str]) -> dict[str, dict[str, str]] | None:
    runs: dict[str, dict[str, str]] = {}
    for i, run_name in enumerate(("run-1", "run-2"), start=1):
        rc, log = spawn_worker(clone, work, run_name,
                               work / "manifest.json")
        urls_log = work / run_name / "urls.log"
        n_urls = (len(urls_log.read_text(encoding="utf-8").splitlines())
                  if urls_log.exists() else 0)
        chk.note(f"{run_name}: worker exit {rc}; URLs attempted {n_urls}; "
                 f"log {log}")
        if rc != EXIT_OK:
            chk.fail(f"{run_name}: worker exited {rc}; see {log}")
            print(f"[4.{i}] {run_name}: FAIL (worker exit {rc}, see {log})")
            return None
        print(f"[4.{i}] {run_name}: worker exit 0; {n_urls} URLs attempted, "
              "all allowlisted")
        runs[run_name] = hash_tree(work / "kit" / "skills")
        if hash_tree(work / "kit" / "skills" / "issue-tracking") \
                != it_baseline:
            chk.fail(f"{run_name}: kit/skills/issue-tracking changed")
            print(f"[4.{i}] {run_name}: FAIL (issue-tracking touched)")
            return None
    for run_name, hashes in runs.items():
        if hashes != baseline:
            diff = diff_trees(baseline, hashes)
            chk.fail(f"{run_name}: kit/skills differs from the original "
                     f"({len(diff)} paths, first: {diff[0]})")
            print(f"[4] {run_name}: FAIL (output differs from original; "
                  f"{len(diff)} paths)")
            return None
    if runs["run-1"] != runs["run-2"]:
        chk.fail("run-1 and run-2 outputs differ")
        print("[4] FAIL (run-1 and run-2 outputs differ)")
        return None
    print("[4] both runs: OK (outputs equal the original and each other; "
          "issue-tracking untouched)")
    return runs


def _write_hashes(work: Path, hashes: dict[str, dict[str, str]]) -> None:
    out = work / "hashes"
    out.mkdir(parents=True, exist_ok=True)
    for name, tree in hashes.items():
        (out / f"{name}-tree.json").write_text(
            json.dumps(tree, indent=1, sort_keys=True) + "\n",
            encoding="utf-8", newline="\n")


def _check(clone: Path, work: Path) -> int:
    _clean_work(work)
    v = load_vendor(clone)
    chk = _Check(clone, work)
    print("vendor_offline: step V1 fixture-repeatability check")
    print(f"clone: {clone}")
    print(f"work:  {work}")
    if not _step_protected(v, chk):
        return chk.finish()
    if not _step_fixtures(clone, work, v, chk):
        return chk.finish()
    copied = _step_copy(clone, work, chk)
    if copied is None:
        return chk.finish()
    baseline, it_baseline = copied
    runs = _step_runs(clone, work, chk, baseline, it_baseline)
    if runs is None:
        return chk.finish()
    _write_hashes(work, {"baseline": baseline,
                         "run-1": runs["run-1"],
                         "run-2": runs["run-2"]})
    return chk.finish()


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    default_clone = Path(__file__).resolve().parent.parent.parent
    ap = argparse.ArgumentParser(
        description="Step V1 offline fixture-repeatability check.")
    ap.add_argument("--clone", type=Path, default=default_clone,
                    help="repo root holding vendor.py and kit/")
    ap.add_argument("--work", type=Path, default=None,
                    help="scratch dir (default: <clone>/../run/V1)")
    ap.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--run", default="run-1")
    ap.add_argument("--manifest", type=Path, default=None)
    ap.add_argument("--demo-reject", action="store_true",
                    help="evidence demo: one URL removed must exit 4")
    return ap.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    clone = args.clone.resolve()
    work = (args.work or clone.parent / "run" / "V1").resolve()

    if args.worker:
        if args.manifest is None:
            print("worker: --manifest is required", file=sys.stderr)
            return EXIT_SETUP
        return worker_main(clone, work, args.run, args.manifest)

    if not (clone / "vendor.py").is_file() or \
            not (clone / "kit" / "skills").is_dir():
        print(f"setup error: {clone} is not a kit repo (need vendor.py and "
              "kit/skills)", file=sys.stderr)
        return EXIT_SETUP
    if work == clone or clone in work.parents:
        print(f"setup error: --work must not be inside the clone: {work}",
              file=sys.stderr)
        return EXIT_SETUP

    if args.demo_reject:
        return demo_reject(clone, work)
    return _check(clone, work)


if __name__ == "__main__":
    sys.exit(main())