"""Run issue-tracking cases from the offline launcher."""

import argparse
import concurrent.futures
import errno
import fcntl
import json
import os
import pty
import re
import select
import shlex
import signal
import subprocess  # noqa: S404 - execute local fixture commands only.
import sys
import tempfile
import termios
import time
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE.parents[1] / "kit/skills/issue-tracking/scripts/issue.sh"
COMMAND_TIMEOUT = 20
RACE_COMMANDS = 2
STATE_DIR = ".opencode/issue-tracking"
S6_REF = re.compile(r"\$\{s6:([a-zA-Z0-9_.-]+)\}")
HEX_ID = re.compile(r"[0-9a-f]{32}")
TASK = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
BINDING = re.compile(r"managed/[0-9a-f]{64}|comment-only/[0-9a-f]{32}")


class SyncError(Exception):
    """Fixture synchronization or observation failed, not a product red."""


class UncapturedID(Exception):
    """A fake reply may depend on a later consent setup command."""


def digest_fields(fields):
    frame = bytearray()
    for field in fields:
        value = str(field).encode("utf-8")
        frame.extend(str(len(value)).encode("ascii") + b":" + value)
    return sha256(frame).hexdigest()


def protocol_values(checkout, spec):
    """Build the wire oracle from frozen protocol fields, not a local task record."""
    operation = spec["operation"]
    event = {"open": "create", "close": "close"}.get(operation)
    if event is None:
        event = spec["step"] if operation == "tick" else spec["event"]
    task = spec["task"]
    if not TASK.fullmatch(task) or not HEX_ID.fullmatch(spec["generation"]):
        raise ValueError("invalid S6 task or generation")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,63}", event):
        raise ValueError("invalid S6 event")
    number, issue_id = spec.get("issue", ""), spec.get("issue_id", "")
    binding = spec.get("binding", "unbound")
    if operation == "open":
        if binding != "unbound" or number != "" or issue_id != "":
            raise ValueError("S6 creation must be unbound")
    elif not (
        BINDING.fullmatch(binding) and positive_id(number) and positive_id(issue_id)
    ):
        raise ValueError("invalid S6 bound target")
    if not positive_id(spec["repo_id"]):
        raise ValueError("invalid S6 repository ID")
    scope = [checkout, "github.com", spec["repo_id"], spec["login"], spec["generation"],
             task, binding, number, issue_id]
    title = spec["title"] if operation == "open" else ""
    human = spec["human"] if operation != "close" else ""
    step = spec["step"] if operation == "tick" else ""
    state = "closed" if operation == "close" else ""
    reason = spec["reason"] if operation == "close" else ""
    op_id = digest_fields(["fleet-issue-op-v1", *scope, operation, event])
    payload_sha = digest_fields([
        "fleet-issue-payload-v1", *scope, operation, event,
        title, human, step, state, reason,
    ])
    identity = f"op_id={op_id} payload_sha={payload_sha} -->"
    marker = ""
    body = ""
    if operation == "close":
        if reason not in {"completed", "not_planned"}:
            raise ValueError("invalid S6 close reason")
        wire = {"state": state, "state_reason": reason}
    elif operation == "open":
        marker = f"<!-- fleet-issue v=1 task={task} {identity}"
        body = f"{human}\n\n{marker}"
        wire = {"title": title, "body": body}
    elif operation in {"comment", "update", "tick"}:
        marker = f"<!-- fleet-event v=1 task={task} op={operation} {identity}"
        suffix = marker if operation == "comment" else f"{spec['creation']}\n{marker}"
        body = f"{human}\n\n{suffix}"
        wire = {"body": body}
    else:
        raise ValueError("unsupported fixture operation")
    wire_json = json.dumps(wire, ensure_ascii=False, separators=(",", ":"))
    wire_hex = wire_json.encode().hex()
    return {"scope": scope, "event": event, "op_id": op_id, "payload_sha": payload_sha,
            "marker": marker, "body": body, "wire_hex": wire_hex}


def positive_id(value):
    return type(value) is int and value > 0


class Oracle:
    """Resolve fixture references from filesystem identity and named consent IDs."""

    def __init__(self, repo, operations, captures):
        git_entry = (repo / ".git").lstat()
        identity = b"\0".join([
            os.fsencode(repo.resolve(strict=True)),
            str(git_entry.st_dev).encode("ascii"),
            str(git_entry.st_ino).encode("ascii"),
        ])
        self.checkout = sha256(identity).hexdigest()
        self.operations = operations
        self.captures = captures
        self.values = {}

    def value(self, ref, chain):
        if ref == "checkout":
            return self.checkout
        name, dot, field = ref.partition(".")
        if not dot and name in self.captures:
            if name not in self.values:
                raise UncapturedID
            return self.values[name]
        if not dot or name in chain:
            raise ValueError("invalid or cyclic S6 fixture reference")
        if name not in self.values:
            spec = self.render(self.operations[name], (*chain, name))
            self.values[name] = protocol_values(self.checkout, spec)
        return self.values[name][field]

    def render(self, obj, chain=()):
        if isinstance(obj, dict):
            if set(obj) == {"$s6"}:
                return self.value(obj["$s6"], chain)
            return {self.render(key, chain): self.render(value, chain)
                    for key, value in obj.items()}
        if isinstance(obj, list):
            return [self.render(value, chain) for value in obj]
        if isinstance(obj, str):
            return S6_REF.sub(lambda match: self.text(match[1], chain), obj)
        return obj

    def text(self, ref, chain):
        value = self.value(ref, chain)
        if not isinstance(value, str):
            raise ValueError("embedded S6 references must be strings")
        return value

    def capture(self, command, repo):
        argv = command["argv"]
        name = command["capture"]
        match argv:
            case ["issue", "approve"]:
                path, key = "approval.json", "generation"
            case ["issue", "enroll", task, _] if TASK.fullmatch(task):
                path, key = f"tasks/{task}.json", "binding_id"
            case _:
                raise ValueError("capture requires approve or explicit enroll")
        record = read_local_record(repo, path)
        value = record.get(key) if isinstance(record, dict) else None
        if not isinstance(value, str) or not HEX_ID.fullmatch(value):
            raise SyncError("consent setup did not supply a valid capture ID")
        self.values[name] = value

    def install_routes(self, path, fixture):
        # Sequential command boundary: no other process writes this case state here.
        def available(template):
            try:
                return self.render(template)
            except UncapturedID:
                return {"missing_consent_capture": True}

        fake = read_state(path)
        fake["routes"] = [
            {**route, "replies": [available(reply) for reply in route["replies"]]}
            for route in fixture.get("routes", [])
        ]
        fake["drift"] = {
            index: available(value) for index, value in fixture.get("drift", {}).items()
        }
        path.write_text(json.dumps(fake) + "\n", encoding="utf-8")


def git(repo, env, *args):
    subprocess.run(  # noqa: S603 - fixed Git executable and fixture argv.
        [str(Path(env["PATH"]) / "git"), *args], cwd=repo, env=env, check=True,
        capture_output=True, timeout=COMMAND_TIMEOUT,
    )


def repo_path(repo, name):
    part = Path(name)
    if part.is_absolute() or not part.parts or {".git", ".."} & set(part.parts):
        raise ValueError("fixture paths must stay inside the disposable checkout")
    return repo / part


def setup_case(root, setup, fake):
    root.mkdir()
    repo = root / "checkout"
    repo.mkdir()
    isolated = root / "home"
    isolated.mkdir()
    scratch_bin = root / "bin"
    scratch_bin.mkdir()
    path = Path(os.environ["PATH"])
    for program in path.iterdir():
        if program.name != "uvx":
            (scratch_bin / program.name).symlink_to(program)
    tmp = root / "tmp"
    tmp.mkdir()
    state = root / "fake-gh.json"
    state.write_text(json.dumps(fake) + "\n", encoding="utf-8")
    env = {
        "PATH": str(scratch_bin),
        "LC_ALL": "C",
        "HOME": str(isolated),
        "TMPDIR": str(tmp),
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_TERMINAL_PROMPT": "0",
        "FAKE_GH_STATE": str(state),
        **{
            f"XDG_{name}": str(isolated / name.lower())
            for name in (
                "CONFIG_HOME", "CACHE_HOME", "DATA_HOME", "STATE_HOME", "RUNTIME_DIR",
                "CONFIG_DIRS", "DATA_DIRS",
            )
        },
    }
    git(repo, env, "init", "--quiet", "--template=")
    git(repo, env, "config", "user.name", "Fixture Author")
    git(repo, env, "config", "user.email", "author@example.invalid")
    origin = setup.get("origin", "https://github.com/demo/widget")
    git(repo, env, "remote", "add", "origin", origin)
    for name, content in setup.get("files", {}).items():
        dest = repo_path(repo, name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, str):
            dest.write_bytes(content.encode())
        else:
            dest.write_bytes(bytes.fromhex(content["hex"]))
    for name in setup.get("directories", []):
        repo_path(repo, name).mkdir(parents=True, exist_ok=True)
    for name in setup.get("fifos", []):
        dest = repo_path(repo, name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        os.mkfifo(dest)
    for name, target in setup.get("symlinks", {}).items():
        dest = repo_path(repo, name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.symlink_to(os.path.relpath(repo_path(repo, target), dest.parent))
    return repo, env, state


def terminal_output(child, master):
    deadline = time.monotonic() + COMMAND_TIMEOUT
    output = bytearray()
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([master], [], [], remaining)[0]:
            raise subprocess.TimeoutExpired(child.args, COMMAND_TIMEOUT)
        try:
            data = os.read(master, 65536)
        except OSError as error:
            if error.errno != errno.EIO:
                raise
            break
        if not data:
            break
        output.extend(data)
    child.wait(timeout=max(0, deadline - time.monotonic()))
    return bytes(output)


@contextmanager
def terminal(argv, cwd, env, stdin, *, synchronized=False):
    """Provide TTY stdin/stdout, with a separate stderr capture."""
    master, slave = pty.openpty()
    try:
        settings = termios.tcgetattr(slave)
        settings[3] &= ~termios.ECHO
        termios.tcsetattr(slave, termios.TCSANOW, settings)
        with tempfile.TemporaryFile(dir=env["TMPDIR"]) as stderr:
            with subprocess.Popen(  # noqa: S603 - local executable and fixture argv.
                argv, cwd=cwd, env=env, stdin=slave, stdout=slave, stderr=stderr,
                start_new_session=synchronized,
            ) as child:
                try:
                    os.close(slave)
                    slave = None
                    if stdin:
                        os.write(master, stdin)
                    yield child, master, stderr
                finally:
                    if synchronized and child.returncode is None:
                        try:
                            os.killpg(child.pid, signal.SIGKILL)
                        except ProcessLookupError:  # Child already exited.
                            child.wait()
                    elif child.poll() is None:
                        child.kill()
    finally:
        os.close(master)
        if slave is not None:
            os.close(slave)


def terminal_result(child, master, stderr):
    stdout = terminal_output(child, master)
    stderr.seek(0)
    return child.returncode, stdout, stderr.read()


def command_args(command, base_env, script):
    executable, *args = command["argv"]
    bin_dir = Path(base_env["PATH"])
    if executable == "issue":
        argv = [str(bin_dir / "bash"), str(script), *args]
    elif executable in {"git", "python3"}:
        argv = [
            str(bin_dir / executable),
            *(str(script) if arg == "{issue}" else arg for arg in args),
        ]
    else:
        raise ValueError("fixture executable must be issue, git or python3")
    env = dict(base_env)
    for name, value in command.get("env", {}).items():
        if not name.startswith(("GH_", "GITHUB_", "OPENCODE")):
            raise ValueError("unsupported fixture environment override")
        if value is None:
            env.pop(name, None)
        else:
            env[name] = value
    stdin = command.get("stdin", "").encode()
    return argv, env, stdin


def run_command(command, repo, base_env, script):
    argv, env, stdin = command_args(command, base_env, script)
    if command.get("tty"):
        with terminal(argv, repo, env, stdin) as child:
            return terminal_result(*child)
    result = subprocess.run(  # noqa: S603 - explicit local executable and fixture argv.
        argv, cwd=repo, env=env, input=stdin, capture_output=True, check=False,
        timeout=COMMAND_TIMEOUT,
    )
    return result.returncode, result.stdout, result.stderr


def flock_waiting(holder, waiter):
    """Match the waiter's blocked flock to the holder's lock."""
    owners, waits = set(), set()
    for line in Path("/proc/locks").read_text(encoding="utf-8").splitlines():
        _, *fields = line.split()
        blocked = fields[:1] == ["->"]
        if blocked:
            fields = fields[1:]
        if fields[:2] != ["FLOCK", "ADVISORY"]:
            continue
        pid, lock = fields[3:5]
        if blocked and pid == str(waiter):
            waits.add(lock)
        elif not blocked and pid == str(holder):
            owners.add(lock)
    return bool(owners & waits)


def wait_for_entered(holder, state):
    deadline = time.monotonic() + COMMAND_TIMEOUT
    while not state.with_suffix(".entered").is_file():
        if holder.poll() is not None:
            raise SyncError("writer exited before entering fake-gh barrier")
        if time.monotonic() >= deadline:
            raise SyncError("fake-gh barrier was not reached")
        time.sleep(0.01)


def observe_wait(holder, waiter):
    deadline = time.monotonic() + COMMAND_TIMEOUT
    while True:
        if holder.poll() is not None:
            raise SyncError("writer exited before release")
        if waiter.poll() is not None:  # waitpid(WNOHANG), preserving the exit status.
            return False
        try:
            if flock_waiting(holder.pid, waiter.pid):
                return True
        except OSError as error:
            raise SyncError("cannot observe flock waits through /proc/locks") from error
        if time.monotonic() >= deadline:
            raise SyncError("waiter neither exited nor showed a blocked flock")
        time.sleep(0.01)


def read_state(path):
    return json.loads(path.read_text(encoding="utf-8"))


def read_local_record(repo, relative):
    path = repo / STATE_DIR / relative
    if path.resolve(strict=True) != path:
        raise SyncError("fixture state path traverses a symlink")
    return read_state(path)


def drift_state(path, drift):
    with path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state = read_state(path)
        state["remote"].update(drift)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(state) + "\n", encoding="utf-8")
        temporary.replace(path)


def inspect_pending(repo, check, failures):
    task = check["task"]
    if not TASK.fullmatch(task):
        raise ValueError("invalid pending inspection task")
    try:
        record = read_local_record(repo, f"tasks/{task}.json")
    except FileNotFoundError:
        failures.append("pending record absent while fake gh parked")
        return
    if (not isinstance(record, dict) or "pending" not in record
            or json.dumps(record["pending"], sort_keys=True)
            != json.dumps(check["equals"], sort_keys=True)):
        failures.append("pending intent differs while fake gh parked")


def synchronized_group(group, repo, env, script, failures):
    """Inspect a parked writer, check a contender, then release or kill."""
    state = Path(env["FAKE_GH_STATE"])
    release = state.with_suffix(".release")
    commands = group.get("parallel", [group])
    sync = group["sync"]
    kill = sync.get("kill_owner", False)
    s6_park = len(commands) == 1 or "pending" in sync or kill
    if s6_park and commands[0]["argv"][0] != "issue":
        raise ValueError("commit park requires the issue CLI as owner")
    if release.exists() or not all(cmd.get("tty") for cmd in commands):
        raise ValueError("synchronization requires PTYs and one barrier per case")
    writer, *others = (command_args(cmd, env, script) for cmd in commands)
    with terminal(writer[0], repo, *writer[1:], synchronized=True) as owner:
        wait_for_entered(owner[0], state)
        if s6_park and not state.with_suffix(".committed").is_file():
            raise SyncError("fake gh did not park after an applied mutation")
        if "pending" in sync:
            inspect_pending(repo, sync["pending"], failures)
        if others:
            (waiter,) = others
            before = len(read_state(state)["calls"])
            with terminal(waiter[0], repo, *waiter[1:], synchronized=True) as contender:
                waited = observe_wait(owner[0], contender[0])
                if not waited:
                    failures.append("waiter exited before writer release")
                new_calls = read_state(state)["calls"][before:]
                if any("mutation" in call for call in new_calls):
                    failures.append("waiter attempted a mutation before writer release")
                if waited and "after_wait" in sync:
                    drift_state(state, sync["after_wait"])
                finish_owner(owner[0], release, kill)
                results = [terminal_result(*owner), terminal_result(*contender)]
        else:
            finish_owner(owner[0], release, kill)
            results = [terminal_result(*owner)]
    if kill and results[0][0] != -signal.SIGKILL:
        raise SyncError("owner did not exit from the injected SIGKILL")
    if "owner_exit" not in sync and results[0][0] != 0:
        raise SyncError("writer did not complete successfully after release")
    return results


def finish_owner(owner, release, kill):
    if owner.poll() is not None:
        raise SyncError("writer exited while fake gh was parked")
    if kill:
        try:
            os.killpg(owner.pid, signal.SIGKILL)
        except ProcessLookupError as error:
            raise SyncError("parked writer process group disappeared") from error
    else:
        release.touch(exist_ok=False)


def run_group(group, repo, env, script, failures):
    if "parallel" not in group:
        if "sync" in group:
            return synchronized_group(group, repo, env, script, failures)
        return [run_command(group, repo, env, script)]
    commands = group["parallel"]
    # Keep races local to one case; the suite schedules cases serially.
    if len(commands) != RACE_COMMANDS:
        raise ValueError("parallel groups require two commands")
    if "sync" in group:
        return synchronized_group(group, repo, env, script, failures)
    with concurrent.futures.ThreadPoolExecutor(max_workers=RACE_COMMANDS) as pool:
        runs = [
            pool.submit(run_command, entry, repo, env, script) for entry in commands
        ]
        return [run.result() for run in runs]


def command_expectations(wanted, results, offset=0):
    failures = []
    pairs = zip(wanted, results, strict=True)
    for index, (want, (code, stdout, stderr)) in enumerate(pairs, start=offset + 1):
        if code != want["exit"]:
            failures.append(f"command {index}: exit {code}, expected {want['exit']}")
        for name, output in (("stdout", stdout), ("stderr", stderr)):
            if name in want and output != want[name].encode():
                failures.append(f"command {index}: {name} differs")
            required = want.get(f"{name}_contains", [])
            if any(needle.encode() not in output for needle in required):
                failures.append(f"command {index}: missing {name} text")
    return failures


def numeric_issue_read(argv):
    match argv:
        case (["api", "--hostname", "github.com", endpoint]
              | ["api", "--hostname", "github.com", "--include", endpoint]):
            return bool(re.match(r"repositories/[0-9]+/issues(?:[/?]|$)", endpoint))
        case _:
            return False


def expectations(expected, results, state):
    failures = command_expectations(expected["commands"], results)
    calls = state.get("calls", [])
    if any(call.get("unknown") for call in calls):
        failures.append("fake gh rejected an unknown or exhausted call")
    attempts = [call["mutation"] for call in calls if "mutation" in call]
    if attempts != expected["attempted"]:
        failures.append("attempted mutations differ")
        attempted_routes = [{k: v for k, v in item.items() if k != "stdin_hex"}
                            for item in attempts]
        expected_routes = [{k: v for k, v in item.items() if k != "stdin_hex"}
                           for item in expected["attempted"]]
        if attempted_routes == expected_routes:
            failures.append("attempted mutation stdin differs")
    if state.get("applied", []) != expected["applied"]:
        failures.append("applied mutations differ")
    if "reads" in expected:
        reads = [call["argv"] for call in calls if numeric_issue_read(call["argv"])]
        if reads != expected["reads"]:
            failures.append("required issue reads differ")
    outputs = [output for _, stdout, stderr in results for output in (stdout, stderr)]
    argv = [b"\0".join(map(os.fsencode, call["argv"])) for call in calls]
    if any(
        needle.encode() in field
        for needle in expected["absent"]
        for field in outputs + argv
    ):
        failures.append("sentinel leaked to stdout, stderr or gh argv")
    return failures


def case_oracle(repo, commands, operations, required_reads):
    captures = [group["capture"] for group in commands if "capture" in group]
    if len(set(captures)) != len(captures) or set(captures) & operations.keys():
        raise ValueError("S6 operation and capture names must be unique")
    strict = (operations or required_reads or captures
              or any(group.get("fixture_setup") or "owner_exit" in group.get("sync", {})
                     for group in commands))
    return Oracle(repo, operations, captures) if strict else None


def validate_group(group, wants, setup):
    if setup and ("parallel" in group or "sync" in group or wants[0]["exit"] != 0):
        raise ValueError("fixture setup must be sequential with expected exit zero")
    if "capture" in group and not group.get("tty"):
        raise ValueError("consent capture requires a PTY")
    sync = group.get("sync", {})
    if "after_wait" in sync and "parallel" not in group:
        raise ValueError("after_wait needs a competing command")
    if "owner_exit" in sync and sync["owner_exit"] != wants[0]["exit"]:
        raise ValueError("owner exit must match its declared command expectation")
    if sync.get("kill_owner") and sync.get("owner_exit") != -signal.SIGKILL:
        raise ValueError("owner SIGKILL requires a declared exit of -9")


def audited_group(group, repo, env, script, index):
    if "parallel" in group or "sync" in group or group["argv"][0] != "issue":
        raise ValueError("audit requires a sequential issue command")
    spec = group["audit"]
    forbidden = [re.compile(pattern) for pattern in spec.get("forbid", [])]
    required = [
        (event, re.compile(pattern)) for event, pattern in spec.get("require", [])
    ]
    if not (forbidden or required) or spec.keys() - {"forbid", "require"}:
        raise ValueError("audit needs explicit path expectations")
    shim = Path(env["PATH"]) / "python3"
    original = shim.readlink()
    python = shim.resolve(strict=True)
    trace = repo.parent / f"audit-{index}.jsonl"
    invocation = shlex.join([
        str(python), "-I", "-S", str(HERE / "audit_child.py"), str(trace),
    ])
    shim.unlink()
    try:
        shim.write_text(
            f'#!/bin/bash\nexec -a python3 {invocation} "$@"\n', encoding="utf-8",
        )
        shim.chmod(0o700)
        result = run_command(group, repo, env, script)
    finally:
        shim.unlink(missing_ok=True)
        shim.symlink_to(original)
    rows = [json.loads(line) for line in trace.read_text(encoding="utf-8").splitlines()]
    if not rows or rows[0] != ["started", []]:
        raise SyncError("child filesystem audit did not start")
    observed = set()
    for event, paths in rows[1:]:
        for path in map(Path, paths):
            if path.is_relative_to(repo):
                name = path.relative_to(repo).as_posix()
                observed.add((event, name))
    failures = []
    if any(pattern.fullmatch(path) for _, path in observed for pattern in forbidden):
        failures.append(
            f"command {index}: private filesystem mutation before gate passed"
        )
    if any(
        not any(event == seen and pattern.fullmatch(path) for seen, path in observed)
        for event, pattern in required
    ):
        failures.append(
            f"command {index}: required child filesystem audit event absent"
        )
    return [result], failures


def audit_control_state(repo, state):
    snapshot = {}
    for path in sorted((repo / ".opencode").rglob("*")):
        key = path.relative_to(repo).as_posix()
        payload = None if path.is_dir() else path.read_bytes()
        if key == f"{STATE_DIR}/approval.json":
            record = json.loads(payload)
            for field, pattern in {
                "checkout_id": r"[0-9a-f]{64}",
                "generation": r"[0-9a-f]{32}",
                "approved_at": r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ",
            }.items():
                if not re.fullmatch(pattern, record[field]):
                    raise SyncError("audit control produced malformed approval state")
                record[field] = f"<{field}>"
            payload = record
        snapshot[key] = (path.stat().st_mode, payload)
    return snapshot, state.read_bytes()


def fixture_task_path(repo, task):
    if not TASK.fullmatch(task):
        raise ValueError("invalid fixture task")
    return repo_path(repo, f"{STATE_DIR}/tasks/{task}.json")


def seed_fixture_task(repo, seed):
    path = fixture_task_path(repo, seed["task"])
    path.parent.mkdir(mode=0o700, exist_ok=True)
    text = json.dumps(seed, ensure_ascii=False, separators=(",", ":"))
    payload = (text + "\n").encode()
    with path.open("xb") as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(payload)
    return payload


def check_fixture_task(repo, check, seeded, failures):
    path = fixture_task_path(repo, check["task"])
    if check.get("absent") and path.exists():
        failures.append("unexpected task record")
    if check.get("unchanged"):
        if (not path.is_file() or path.resolve(strict=True) != path
                or path.read_bytes() != seeded[check["task"]]):
            failures.append("seeded task bytes changed")
    expected = check.get("fields", {})
    if expected:
        try:
            record = read_local_record(repo, f"tasks/{check['task']}.json")
            for field, value in expected.items():
                record_field = record
                for key in field.split("."):
                    record_field = record_field[key]
                if record_field != value:
                    failures.append("fixture task field differs")
        except (KeyError, FileNotFoundError, TypeError):
            failures.append("fixture task field absent")


def exercise_case(case, repo, env, state, script):
    commands, expected = case["commands"], case["expect"]
    fake = case.get("fake", {})
    oracle = case_oracle(repo, commands, case.get("s6", {}),
                         "reads" in expected or "s6" in case)
    failures, results, setup_indices, seeded = [], [], set(), {}
    for group in commands:
        setup = "capture" in group or group.get("fixture_setup")
        index = len(results)
        wants = expected["commands"][index:index + len(group.get("parallel", [group]))]
        validate_group(group, wants, setup)
        resolved = group
        if oracle:
            oracle.install_routes(state, fake)
            resolved = oracle.render(group)
        if "seed_task" in resolved:
            seed = resolved["seed_task"]
            seeded[seed["task"]] = seed_fixture_task(repo, seed)
        no_gh = resolved.get("no_gh")
        calls_before = len(read_state(state).get("calls", [])) if no_gh else None
        if "audit" in resolved:
            batch, violations = audited_group(resolved, repo, env, script, index + 1)
            failures.extend(violations)
        else:
            batch = run_group(resolved, repo, env, script, failures)
        if oracle or no_gh:
            observed = read_state(state)
            check_fake(observed, strict=True)
            if no_gh and len(observed.get("calls", [])) != calls_before:
                failures.append("command called gh despite local refusal")
        if setup:
            if command_expectations(oracle.render(wants), batch):
                raise SyncError("fixture setup command did not meet its expectation")
            setup_indices.add(index)
            if "capture" in resolved:
                oracle.capture(resolved, repo)
        results.extend(batch)
        if "check_task" in resolved:
            check_fixture_task(repo, resolved["check_task"], seeded, failures)
    observed = read_state(state)
    check_fake(observed, strict=any("sync" in group for group in commands))
    if oracle:
        expected = oracle.render(expected)
    failures += expectations(expected, results, observed)
    return failures, results, setup_indices


def run_case(path, run_root, script, red):
    label = path.relative_to(HERE / "cases").as_posix()
    try:
        case = json.loads(path.read_text(encoding="utf-8"))
        commands = case["commands"]
        expected = case["expect"]
        count = sum(len(group.get("parallel", [group])) for group in commands)
        if not count or count != len(expected["commands"]):
            raise ValueError("every command needs an expectation")
        fake = case.get("fake", {})
        routes = fake.get("routes", [])
        if len({tuple(route["argv"]) for route in routes}) != len(routes):
            raise ValueError("duplicate fake gh routes")
        root = run_root / path.parent.name / path.stem
        root.parent.mkdir(parents=True, exist_ok=True)
        repo, env, state = setup_case(root, case.get("setup", {}), fake)
        failures, results, setup_indices = exercise_case(case, repo, env, state, script)
        if case.get("audit_equivalence"):
            if not any("audit" in group for group in commands):
                raise ValueError("audit control requires an audited command")
            plain_repo, plain_env, plain_state = setup_case(
                root.with_name(root.name + ".plain"), case.get("setup", {}), fake,
            )
            plain_case = {**case, "commands": [
                {key: value for key, value in group.items() if key != "audit"}
                for group in commands
            ]}
            plain_failures, plain_results, _ = exercise_case(
                plain_case, plain_repo, plain_env, plain_state, script,
            )
            reference_state = audit_control_state(plain_repo, plain_state)
            snapshot = audit_control_state(repo, state)
            if (
                plain_failures
                or (results, snapshot) != (plain_results, reference_state)
            ):
                failures.append(
                    "audit control differs from independent uninstrumented execution"
                )
        if red:
            needle = case["red"].encode()
            output = [out for index, (_, stdout, stderr) in enumerate(results)
                      if index not in setup_indices for out in (stdout, stderr)]
            output.extend(failure.encode() for failure in failures)
            if failures and needle and any(needle in field for field in output):
                return True, f"RED {label}: expected reason observed"
            failures = ["expected red reason not observed"]
        if failures:
            return False, f"FAIL {label}: " + "; ".join(failures)
    except SyncError as error:
        return False, f"FAIL {label}: synchronization error ({error})"
    except (
        OSError, ValueError, KeyError, TypeError, UncapturedID,
        subprocess.SubprocessError,
    ) as error:
        # Do not echo fixture-provided input, subprocess streams or command arguments.
        return False, f"FAIL {label}: harness error ({type(error).__name__})"
    return True, f"PASS {label}"


def check_fake(observed, *, strict):
    if observed.get("harness_error"):
        raise SyncError("fake gh could not render its fixture reply")
    if strict and any(call.get("unknown") for call in observed.get("calls", [])):
        raise SyncError("fake gh rejected an unknown or exhausted call")


def tmpfs_mounted(path):
    """True when path is the mount point of a tmpfs in this namespace."""
    target = str(path)
    with open("/proc/self/mountinfo", encoding="utf-8") as table:
        for line in table:
            fields = line.split()
            if "-" not in fields:
                continue
            mark = fields.index("-")
            if mark + 1 >= len(fields) or fields[mark + 1] != "tmpfs":
                continue
            mount_point = re.sub(
                r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), fields[4])
            if mount_point == target:
                return True
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", action="append", help="repeatable glob under cases/")
    parser.add_argument("--script", type=Path, default=SCRIPT, help="issue.sh snapshot")
    parser.add_argument("--red", action="store_true", help="require recorded failure")
    args = parser.parse_args()
    run_root = os.environ.get("ISSUE_TEST_ROOT")
    net_ns = os.readlink("/proc/self/ns/net")
    if (
        not run_root or os.environ.get("ISSUE_TEST_NET_NS") != net_ns
        or not (Path(run_root) / "preflight-passed").is_file()
    ):
        parser.error("launch through tests/issue-tracking/isolate.sh")
    root = Path(run_root)
    case_dir = HERE / "cases"
    cases = set()
    for pattern in args.case or ["*/*.json"]:
        matched = {path for path in case_dir.glob(pattern) if path.suffix == ".json"
                   and path.is_file() and path.parent.parent == case_dir}
        if not matched:
            parser.error(f"no cases matched: {pattern}")
        cases.update(matched)
    if not tmpfs_mounted(root / "tmpfs"):
        parser.error("case workspace tmpfs is not mounted")
    # One case at a time leaves room for the two subprocesses in a race fixture.
    run_root = root / "tmpfs" / "cases"
    run_root.mkdir()
    script = args.script.resolve()
    results = [run_case(path, run_root, script, args.red) for path in sorted(cases)]
    report = "\n".join(line for _, line in results) + "\n"
    (root / "report.txt").write_text(report, encoding="utf-8")
    print(report, end="")
    return 0 if all(ok for ok, _ in results) else 1


if __name__ == "__main__":
    sys.exit(main())
