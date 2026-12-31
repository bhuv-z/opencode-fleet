"""Observe filesystem mutations in one isolated issue.py invocation."""

import json
import os
import sys
import threading
from importlib.machinery import SourceFileLoader
from types import ModuleType


def audit_script(trace, script, args):
    # CPython's open event omits dir_fd. Supply that context without changing
    # the path, flags, descriptor, return value, or exception of os.open.
    local = threading.local()
    real_open = os.open
    write_flags = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
    if hasattr(os, "O_TMPFILE"):
        write_flags |= os.O_TMPFILE & ~os.O_DIRECTORY

    def open_at(path, flags, mode=0o777, *, dir_fd=None):
        previous = getattr(local, "dir_fd", None)
        local.dir_fd = dir_fd
        try:
            return real_open(path, flags, mode, dir_fd=dir_fd)
        finally:
            local.dir_fd = previous

    def absolute(path, fd=None):
        if isinstance(path, int):
            return os.readlink(f"/proc/self/fd/{path}")
        path = os.fsdecode(path)
        if fd not in (None, -1) and not os.path.isabs(path):
            path = os.path.join(os.readlink(f"/proc/self/fd/{fd}"), path)
        return os.path.abspath(path)

    with open(script, "rb") as source:
        code = compile(source.read(), script, "exec")
    main = ModuleType("__main__")
    main.__file__ = script
    main.__loader__ = SourceFileLoader("__main__", script)
    main.__cached__ = None
    sys.modules["__main__"] = main
    sys.argv = [script, *args]
    sys.orig_argv = [sys.orig_argv[0], "-I", "-S", *sys.argv]

    # The non-removable hook owns the line-buffered stream until shutdown.
    stream = open(trace, "x", encoding="utf-8", buffering=1)  # noqa: SIM115

    def observe(event, values):
        if event == "open" and values[2] & write_flags:
            paths = [absolute(values[0], getattr(local, "dir_fd", None))]
        elif event == "os.mkdir":
            paths = [absolute(values[0], values[2])]
        elif event in {"os.remove", "os.rmdir"}:
            paths = [absolute(*values)]
        elif event in {"os.rename", "os.link"}:
            paths = [absolute(values[0], values[2]), absolute(values[1], values[3])]
        elif event == "os.symlink":
            paths = [absolute(values[1], values[2])]
        else:
            return
        stream.write(json.dumps([event, paths]) + "\n")

    sys.addaudithook(observe)
    os.open = open_at
    stream.write('["started", []]\n')
    exec(code, main.__dict__)  # noqa: S102 - same local script as issue.sh.


if __name__ == "__main__":
    trace_path, isolated, no_site, script_path, *script_args = sys.argv[1:]
    if (isolated, no_site) != ("-I", "-S") or not (
        sys.flags.isolated and sys.flags.no_site
    ):
        sys.exit("audit shim expects an isolated issue.py invocation")
    audit_script(trace_path, script_path, script_args)
