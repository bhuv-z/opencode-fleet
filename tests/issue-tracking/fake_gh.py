"""Strict, persistent fake for the gh subprocess seam."""

import fcntl
import json
import os
import signal
import sys
import time
from pathlib import Path

UNKNOWN = 97
BARRIER_TIMEOUT = 60


def response_stdout(response, remote):
    if "stdout_json" in response:
        if "stdout" in response or "stdout_from" in response:
            raise ValueError("fake response has multiple stdout sources")
        text = json.dumps(
            response["stdout_json"], ensure_ascii=False, separators=(",", ":"),
        )
        return (response.get("stdout_prefix", "") + text).encode()
    if "stdout_from" in response:
        return (json.dumps(remote[response["stdout_from"]]) + "\n").encode()
    return response.get("stdout", "").encode()


def reply(state, argv, stdin):
    """Match an exact call and record its attempt and effects under the lock."""
    calls = state.setdefault("calls", [])
    matches = [route for route in state.get("routes", []) if route["argv"] == argv]
    route = matches[0] if matches else {}
    attempt = {"argv": argv, "stdin_hex": stdin.hex()}
    calls.append(attempt)
    mutation = route.get("mutation")
    if mutation is not None:
        attempt["mutation"] = {**mutation, "argv": argv, "stdin_hex": stdin.hex()}

    replies = route.get("replies", [])
    occurrence = sum(call["argv"] == argv for call in calls) - 1
    index = occurrence
    if index >= len(replies) and route.get("repeat"):
        index = len(replies) - 1
    if not 0 <= index < len(replies):
        attempt["unknown"] = True
        return UNKNOWN, b"", b"fake gh: unrecognized or exhausted call\n", False, None

    response = replies[index]
    if response.get("missing_consent_capture"):
        raise ValueError("reply needs an unavailable consent ID")
    park = response.get("park")
    applies = mutation is not None and response.get("apply", True)
    if park is not None and (park != "commit" or not applies or response.get("block")):
        raise ValueError("commit park requires an applied mutation and no legacy block")
    remote = state.setdefault("remote", {})
    if applies:
        state.setdefault("applied", []).append(attempt["mutation"])
    remote.update(response.get("set", {}))
    stdout = response_stdout(response, remote)
    drift = state.get("drift", {}).get(str(len(calls)), {})
    if drift.get("missing_consent_capture"):
        raise ValueError("drift needs an unavailable consent ID")
    remote.update(drift)
    barrier = park or ("block" if response.get("block") else None)
    return (
        response.get("exit", 0),
        stdout,
        response.get("stderr", "").encode(),
        response.get("kill", False),
        barrier if index == occurrence else None,
    )


def wait_for_release(path, park):
    """Park the accepted reply without keeping the fake's state lock."""
    if park == "commit":
        path.with_suffix(".committed").touch(exist_ok=False)
    path.with_suffix(".entered").touch(exist_ok=False)
    release = path.with_suffix(".release")
    deadline = time.monotonic() + BARRIER_TIMEOUT
    while not release.is_file():
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.01)
    return True


def main():
    """Commit state before returning output, error or an injected kill."""
    if "FAKE_GH_STATE" not in os.environ:
        print("fake gh: missing isolated state", file=sys.stderr)
        return UNKNOWN
    path = Path(os.environ["FAKE_GH_STATE"])
    stdin = b"" if sys.stdin.isatty() else sys.stdin.buffer.read()
    with path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = json.loads(path.read_text(encoding="utf-8"))
        try:
            code, stdout, stderr, kill, park = reply(state, sys.argv[1:], stdin)
        except (KeyError, TypeError, ValueError):
            state["harness_error"] = True
            code, stdout, stderr = UNKNOWN, b"", b"fake gh: invalid fixture\n"
            kill, park = False, None
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(state) + "\n", encoding="utf-8")
        temporary.replace(path)
    if park and not wait_for_release(path, park):
        print("fake gh: barrier release not observed", file=sys.stderr)
        return UNKNOWN
    if kill:
        os.kill(os.getpid(), signal.SIGKILL)
    sys.stdout.buffer.write(stdout)
    sys.stderr.buffer.write(stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
