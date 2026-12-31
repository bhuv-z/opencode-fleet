"""Mirror fleet progress to a GitHub issue, labelling each post with its actor."""

import errno
import fcntl
import hashlib
import json
import locale
import os
import pwd
import re
import secrets
import shutil
import socket
import stat
import subprocess  # nosec B404  # noqa: S404 - invoke Git and gh without a shell.
import sys
import time
from collections.abc import Callable, Iterable, Iterator
from contextlib import ExitStack, contextmanager, nullcontext, suppress
from itertools import islice
from typing import NamedTuple, NoReturn, TypeVar
from unicodedata import category, normalize

USAGE = """usage: issue.sh check
       issue.sh approve                      (your own terminal)
       issue.sh enroll  <task> <issue>       (your own terminal)
       issue.sh revoke  [<task>]             (your own terminal)
       issue.sh resolve <task> confirm|abandon (your own terminal)
       issue.sh open    <task> <actor> <event>
       issue.sh update  <issue> <task> <event>
       issue.sh comment <issue> <task> <actor> <event> [--via <poster>]
       issue.sh tick    <issue> <step-id>...
       issue.sh close   <issue> completed|not-planned
       issue.sh closes-line <task>"""

ORIGIN = re.compile(
    r"(?:https://(?:[^/@]+@)?github\.com/|git@github\.com:|ssh://git@github\.com/)"
    r"([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)"
)
ASCII_LOCALE = locale.nl_langinfo(locale.CODESET) == "ANSI_X3.4-1968"
MAX_TEXT = 60000
INPUT_CAP = 64 * 1024
DIRECTORY_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
MAX_HITS = 5
MIN_TICK_ARGS = 2
GENERIC_IDENTITIES = {
    "root", "user", "users", "admin", "administrator", "ubuntu", "debian",
    "node", "runner", "localhost",
}

ABSOLUTE_PATH = "absolute path; use one relative to the project root"
PATH_SEPARATORS = "/\\／＼∕⁄⧵"
PATH_TOKEN = re.compile(rf"[\w.~$\-{re.escape(PATH_SEPARATORS)}]+")
PATH_RULES = (
    r"(^|[^]A-Za-z0-9_.*)}-])/+[A-Za-z0-9_.~$-]",
    r"(?i)(^|[^A-Za-z0-9.-])/+(home|users|root|tmp|private|etc|var|usr|opt|mnt|"
    r"media|srv|proc|sys|dev|volumes|workspaces?|[a-z])/",
    r"(^|[^A-Za-z0-9_])-[A-Za-z]/[A-Za-z]",
    r"(^|[^A-Za-z0-9])[A-Za-z]:[\\/]",
    r"(?i)(^|[^A-Za-z0-9_.-])\\+[A-Za-z0-9_.$-]+\\",
)
TEXT_RULES = (
    ("file link", r"(?i)file:/"),
    ("home folder path", r"~[A-Za-z0-9_-]*[/\\]"),
    ("home folder variable", r"(?i)\$\{?(HOME|USERPROFILE)|\$env:|"
     r"%(USERPROFILE|HOMEPATH|APPDATA|LOCALAPPDATA|TEMP|TMP|USERNAME)%"),
    ("path outside the project", r"(^|[^.])\.\.[/\\]"),
    ("encoded slash or character", r"(?i)%(2f|5c|3a)|&#|&(sol|bsol);"),
    ("email address",
     r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"),
    ("@mention; put package names in backticks", r"(^|[^A-Za-z0-9`])@[A-Za-z0-9]"),
    ("phone number", r"\+[0-9][0-9 ().-]{7,}[0-9]|"
     r"(^|[^0-9])\(?[0-9]{3}\)?[-. ][0-9]{3}[-. ][0-9]{4}([^0-9]|$)"),
    ("ID or card number", r"(^|[^0-9-])[0-9]{3}-[0-9]{2}-[0-9]{4}([^0-9-]|$)|"
     r"(^|[^0-9A-Fa-f])([0-9][ -]?){12,18}[0-9]([^0-9A-Fa-f]|$)"),
)
CREDENTIAL_RULES = (
    r"(?i:gh[pousr]_[A-Za-z0-9]{16}|github_pat_|sk-[A-Za-z0-9_-]{16}|AKIA[0-9A-Z]{12})|"
    r"AIza[0-9A-Za-z_-]{20}|xox[abeprs]-|eyJ[A-Za-z0-9_-]{8,}\.eyJ|PRIVATE KEY|"
    r"://[^/ ]+:[^/ @]+@",
    r"(?i)(?<![a-z0-9])(?:gh[pousr]_|sk-|akia)[a-z0-9_-]*(?=[^\x00-\x7f])(?u:\w)",
    r"(?i)\b(?:authorization[ \t]*:|(?:bearer|basic)[ \t]+\S)",
    r"""(?i)(?<![a-z0-9])(?:password|passwd|pwd|secret|token|api[_-]?key|"""
    r"""private[_-]?key|client[_-]?secret)["']?[ \t]*[=:][ \t]*"""
    r"""(?:"[^"\r\n]|'[^'\r\n]|[^\s"'])""",
)
# Common mixed-script lookalikes in credential labels and prefixes. This is
# a matching view only, not a transliteration of the outbound text.
CREDENTIAL_LOOKALIKES = str.maketrans(
    "АВСЕКМНОРЅТХаеіорсѕхуΑΒΕΖΗΙΚΜΝΟΡΤΧαεικορτυχω",
    "ABCEKMHOPSTXaeiopcsxyABEZHIKMNOPTXaeikoptyxw",
)
IPV4 = (
    r"(?<![0-9.vV])(?!(?:127\.0\.0\.1|0\.0\.0\.0)(?![0-9]|\.[0-9]))"
    r"(?:[0-9]{1,3}\.){3}[0-9]{1,3}(?![0-9]|\.[0-9])"
)
HEX_GROUPS = r"[0-9a-f]{1,4}(?::[0-9a-f]{1,4}){0,6}"
IPV6_OR_HARDWARE = (
    r"(?i)(?:[0-9a-f]{1,4}:){4,}[0-9a-f]{0,4}|"
    rf"(?<![a-z0-9:])(?:{HEX_GROUPS})?::(?:{HEX_GROUPS})?(?![a-z0-9:])"
)



HOST = "github.com"
GH_TIMEOUT = 120
RESPONSE_CAP = 4 * 1024 * 1024
READ_CAP = 256 * 1024
WRITE_CAP = READ_CAP // 2  # A written record always fits back under the read cap.
RECORD_VERSION = 1
TASK_VERSION = 2
MAX_LINE = 256
PAGE_SIZE = 100
MAX_PAGES = 50
REFUSED_CLOSES = 3
STATE_DIR = ".opencode/issue-tracking"
DENYLIST_FILE = ".opencode/issue-denylist.txt"
CHECKOUT_LOCK = "checkout"
APPROVAL_FILE = f"{STATE_DIR}/approval.json"
CHECKOUT_LOCK_FILE = f"{STATE_DIR}/locks/{CHECKOUT_LOCK}.lock"
POST_PATHS = (APPROVAL_FILE, CHECKOUT_LOCK_FILE, DENYLIST_FILE)
# Environment names that can redirect gh to another host, repo or config.
OVERRIDES = (
    "GH_HOST", "GH_REPO", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN",
    "GH_CONFIG_DIR",
)
NAME = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
LOGIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.\[\]-]{0,63}")
TASK_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
EVENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,63}")
GENERATION = re.compile(r"[0-9a-f]{32}")
CHECKOUT_ID = re.compile(r"[0-9a-f]{64}")
VISIBILITIES = frozenset({"public", "private", "internal"})
ISSUE_STATES = frozenset({"open", "closed"})
CLOSE_REASONS = frozenset({"completed", "not_planned"})
STATE_REASONS = CLOSE_REASONS | {"reopened"}
ALLOWED = {
    "managed": frozenset({"comment", "update", "tick", "close", "closes-line"}),
    "comment-only": frozenset({"comment"}),
}
APPROVAL_KEYS = frozenset({
    "version", "kind", "checkout_id", "generation", "host", "repo_id", "repo",
    "visibility", "login", "approved_at",
})
TASK_KEYS = frozenset({
    "version", "kind", "checkout_id", "task", "scope", "binding_id",
    "body", "body_op", "pending", "basis", "receipts", "prior",
})
INTENT_KEYS = frozenset({"scope", "operation", "event", "op_id", "payload_sha"})
PROTOCOL_MARKER = re.compile(r"<!--\s*fleet-(?:issue|event)\b")
NOT_APPROVED = "issue tracking is not approved; ask the user to run approve"
NO_CONSENT = "no consent for this task and issue; ask the user to run enroll"
BAD_RESPONSE = "unexpected response from GitHub"
UNCONFIRMED = (
    "the GitHub write was not confirmed; nothing was retried; "
    "ask the user to check the issue and run resolve"
)
LEGACY_UPDATE = "issue body was created by an older version; update it by hand"
DIFFERENT = "this event already has different input; nothing was posted"
ENVELOPE_CHANGED = (
    "the issue body no longer matches its creation header and footer; "
    "leaving it alone"
)
HEADER_HIT = (
    "a denylist term matches the generated header (repository name); "
    "nothing was posted"
)
FOOTER_HIT = "a denylist term matches the generated footer; nothing was posted"
GENERATED_HIT = "a denylist term matches generated post text; nothing was posted"
# The footer begins here; nothing in a draft is ever searched for it.
TAIL_START = '\n\n<br clear="all">\n\n---\n<sub>'
MAX_ENVELOPE = 2048
MAX_LINKED_ID = 10**12 - 1  # S4 blocks a 13-digit run; 12 digits pass.
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/@#+-]{0,127}")
IMAGE_SEGMENT = re.compile(r"[A-Za-z0-9_.-]+")
ASSETS = {
    "arbiter": "arbiter", "builder": "builder", "builder-bulk": "builder-bulk",
    "builder-judgment-claude": "builder-judgment",
    "builder-judgment-gpt": "builder-judgment", "coordinator": "coordinator",
    "critic": "critic", "lead": "lead", "runner": "runner",
    "runner-fast": "runner-fast", "scout": "scout", "scribe": "scribe",
    "visual": "visual",
}
EMOJI = {"left": "⚙️", "right": "↩️"}
T = TypeVar("T")


def usage() -> NoReturn:
    print(USAGE, file=sys.stderr)
    raise SystemExit(2)


class Refused(SystemExit):
    def __init__(self, message: str, code: int = 1) -> None:
        super().__init__(code)
        self.message = message


def die(message: str) -> NoReturn:
    raise Refused(message)


def slug(field: str, value: str) -> None:
    alphabet = "a-z0-9" if field == "task" else "A-Za-z0-9"
    punctuation = "_-" if field == "actor" else "-"
    if not re.fullmatch(rf"[{alphabet}][{alphabet}{punctuation}]{{0,63}}", value):
        die(f"invalid {field} identifier")




def number(value: str) -> None:
    if not re.fullmatch(r"[0-9]{1,12}", value):
        die("issue must be a number")


def run(  # noqa: PLR0913 - one keyword-only option set.
    argv: list[str | bytes],
    *,
    capture: bool = False,
    quiet: bool = False,
    capture_error: bool = False,
    stdin: bytes | None = None,
    timeout: float | None = None,
) -> subprocess.CompletedProcess[bytes]:
    # Executables are fixed by the caller. GitHub input stays in argv elements or stdin.
    error_stream = subprocess.DEVNULL if quiet else None
    feed = {"input": stdin} if stdin is not None else {"stdin": subprocess.DEVNULL}
    return subprocess.run(  # nosec B603  # noqa: S603
        argv, check=False, env={**os.environ, "GH_PROMPT_DISABLED": "1"},
        stdout=subprocess.PIPE if capture else subprocess.DEVNULL if quiet else None,
        stderr=subprocess.PIPE if capture_error else error_stream,
        timeout=timeout, **feed,
    )


def substituted(data: bytes) -> str:
    """Preserve the bytes Bash retains after command substitution."""
    return os.fsdecode(data.replace(b"\0", b"").rstrip(b"\n"))




def require_root() -> None:
    result = run(["git", "rev-parse", "--show-toplevel"], capture=True, quiet=True)
    top = os.fsdecode(result.stdout.removesuffix(b"\n"))
    if result.returncode or not os.path.isabs(top) or (
        os.path.realpath(top) != os.path.realpath(".")
    ):
        die("run from the project root")




class Rejected(Exception):
    """A GitHub response did not have the expected shape."""


class Unavailable(Rejected):
    """GitHub did not return a usable response."""


def reject() -> NoReturn:
    raise Rejected


def api(
    endpoint: str, *, method: str | None = None, payload: bytes | None = None,
    include: bool = False,
) -> bytes:
    """Call the explicit github.com API. Raw gh output is never shown."""
    argv = ["gh", "api", "--hostname", HOST]
    if include:
        argv.append("--include")
    if method is not None:
        argv += ["--method", method, "--input", "-"]
    argv.append(endpoint)
    try:
        result = run(
            argv, capture=True, capture_error=True, stdin=payload, timeout=GH_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise Unavailable from error
    if result.returncode or len(result.stdout) > RESPONSE_CAP:
        raise Unavailable
    return result.stdout


def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        reject()
    return obj


def parse_json(data: bytes) -> object:
    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=unique_object)
        # Reject strings decoded to lone surrogates and non-JSON numeric values.
        encode(value)
        return value
    except (ValueError, RecursionError):
        reject()


def encode(value: object) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, allow_nan=False, separators=(",", ":"),
    ).encode("utf-8")


def fetch(endpoint: str, parser: Callable[[object], T]) -> T:
    try:
        return parser(parse_json(api(endpoint)))
    except Unavailable:
        die("cannot read from GitHub")
    except Rejected:
        die(BAD_RESPONSE)


def is_int(value: object) -> bool:
    return type(value) is int and value > 0


def is_str(value: object, pattern: re.Pattern[str]) -> bool:
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def one_of(value: object, options: Iterable[str]) -> bool:
    return isinstance(value, str) and value in options


def fields(obj: object, keys: tuple[str, ...]) -> list[object]:
    if not isinstance(obj, dict):
        reject()
    return [obj.get(key) for key in keys]


class Repo(NamedTuple):
    ident: int
    name: str
    visibility: str
    issues: bool


def parse_repo(obj: object) -> Repo:
    ident, name, visibility, private, issues = fields(
        obj, ("id", "full_name", "visibility", "private", "has_issues"),
    )
    if not (
        is_int(ident) and is_str(name, NAME) and one_of(visibility, VISIBILITIES)
        and type(private) is bool and private == (visibility != "public")
        and type(issues) is bool
    ):
        reject()
    return Repo(ident, name, visibility, issues)


def parse_login(obj: object) -> str:
    (login,) = fields(obj, ("login",))
    if not is_str(login, LOGIN):
        reject()
    return login


class Issue(NamedTuple):
    ident: int
    number: int
    author: str
    title: str
    body: str | None
    state: str
    state_reason: str | None


def parse_issue(obj: object, *, allow_pr: bool = False) -> Issue:
    ident, num, user, title, body, state, reason = fields(
        obj, ("id", "number", "user", "title", "body", "state", "state_reason"),
    )
    if (
        ("pull_request" in obj and not (
            allow_pr and isinstance(obj["pull_request"], dict)
        ))
        or not is_int(ident) or not is_int(num) or not isinstance(title, str)
        or "body" not in obj or (body is not None and not isinstance(body, str))
        or not one_of(state, ISSUE_STATES) or (
            reason is not None and not one_of(reason, STATE_REASONS)
        )
    ):
        reject()
    return Issue(ident, num, parse_login(user), title, body, state, reason)


class Comment(NamedTuple):
    ident: int
    author: str
    body: str


def parse_comment(obj: object) -> Comment:
    ident, user, body = fields(obj, ("id", "user", "body"))
    if not is_int(ident) or not isinstance(body, str):
        reject()
    return Comment(ident, parse_login(user), body)


def stamp() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def refuse_overrides() -> None:
    # Present counts, even when empty: an empty value still redirects gh.
    if any(name in os.environ for name in OVERRIDES):
        die("a GitHub environment override is set; unset it and try again")


def origin_repo() -> str:
    # Always name the repo from origin: in a fork, gh can default to the parent.
    if shutil.which("gh") is None:
        die("gh is not installed")
    try:
        result = run(["git", "remote", "get-url", "origin"], capture=True, quiet=True)
    except OSError:
        die("no origin remote")
    if result.returncode:
        die("no origin remote")
    match = ORIGIN.fullmatch(substituted(result.stdout))
    if match is None:
        die("origin is not a github.com repository")
    return f"{match[1]}/{match[2].removesuffix('.git')}"


def require_private(*paths: str) -> None:
    """Refuse unless the local private paths are ignored and untracked."""
    probes = tuple(dict.fromkeys(paths))
    trees = {
        path.rsplit("/", 1)[0] for path in probes if path.startswith(".opencode/plan/")
    }
    index_error = "a private local path is tracked by Git or Git cannot be read"
    try:
        tracked = run(
            ["git", "--literal-pathspecs", "ls-files", "-z", "--", STATE_DIR,
             *sorted(trees), *probes], capture=True, quiet=True,
        )
    except OSError:
        die(index_error)
    if tracked.returncode or tracked.stdout:
        die(index_error)
    ignore_error = "a private local path is not ignored by Git"
    for probe in probes:
        try:
            ignored = run(
                ["git", "check-ignore", "-q", "--no-index", "--", probe], quiet=True,
            )
        except OSError:
            die(ignore_error)
        if ignored.returncode:
            die(ignore_error)


def state_path(area: str, name: str) -> str:
    return f"{STATE_DIR}/{area}/{name}" if area else f"{STATE_DIR}/{name}"


def temp_name(name: str) -> str:
    return f".{name}.{secrets.token_hex(8)}.tmp"


def require_terminal() -> None:
    # A person at a terminal: an agent session sets OPENCODE* and has no terminal.
    if any(name.startswith("OPENCODE") for name in os.environ):
        die("run this command in your own terminal, not from an agent session")
    if not (os.isatty(0) and os.isatty(1)):
        die("this command needs an interactive terminal")


def checkout_id(root: int) -> str:
    info = os.stat(".git", dir_fd=root, follow_symlinks=False)
    where = os.fsencode(os.path.realpath("."))
    seed = where + f"\0{info.st_dev}\0{info.st_ino}".encode()
    return hashlib.sha256(seed).hexdigest()


def read_bounded(fd: int) -> bytes | None:
    """Read at most READ_CAP bytes from a regular file; None otherwise."""
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        return None
    data = bytearray()
    while chunk := os.read(fd, READ_CAP + 1 - len(data)):
        data.extend(chunk)
        if len(data) > READ_CAP:
            return None
    return bytes(data)


def decode_record(data: bytes | None) -> dict[str, object] | None:
    try:
        record = parse_json(data or b"")
    except Rejected:
        return None
    return record if isinstance(record, dict) else None


def state_bytes(record: dict[str, object]) -> bytes:
    data = encode(record) + b"\n"
    if len(data) > WRITE_CAP:
        die("local record is too large")
    return data


class Store:
    """Descriptor-relative, no-follow view of .opencode/issue-tracking."""

    def __init__(self, dirs: dict[str, int]) -> None:
        self.dirs = dirs

    def read_bytes(self, area: str, name: str) -> bytes | None:
        """Return bounded state bytes, or None only if the file is absent."""
        try:
            fd = os.open(
                name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                dir_fd=self.dirs[area],
            )
        except FileNotFoundError:
            return None
        try:
            data = read_bounded(fd)
        finally:
            os.close(fd)
        if data is None:
            die("local state is not usable")
        return data

    def read(
        self, area: str, name: str, *, lenient: bool = False,
    ) -> dict[str, object] | None:
        """Return the record, None if absent, or None for unusable if lenient."""
        try:
            data = self.read_bytes(area, name)
            if data is None:
                return None
            record = decode_record(data)
        except (OSError, Refused):
            record = None
        if record is None and not lenient:
            die("local state is not usable")
        return record

    def write(
        self, area: str, name: str, record: dict[str, object],
        *, temporary: str | None = None,
    ) -> None:
        temporary = temp_name(name) if temporary is None else temporary
        with self.stage(area, name, temporary, state_bytes(record)):
            require_private(state_path(area, name), state_path(area, temporary))
            self.replace(area, temporary, name)

    @contextmanager
    def stage(
        self, area: str, name: str, temporary: str, data: bytes,
    ) -> Iterator[None]:
        require_private(state_path(area, name), state_path(area, temporary))
        directory = self.dirs[area]
        fd = os.open(
            temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600,
            dir_fd=directory,
        )
        try:
            try:
                view = memoryview(data)
                while view:
                    view = view[os.write(fd, view):]
                os.fsync(fd)
            finally:
                os.close(fd)
            os.fsync(directory)
            yield
        finally:
            self.remove(area, temporary)

    def replace(self, area: str, temporary: str, name: str) -> None:
        directory = self.dirs[area]
        os.replace(temporary, name, src_dir_fd=directory, dst_dir_fd=directory)
        os.fsync(directory)

    def remove(self, area: str, name: str) -> None:
        with suppress(FileNotFoundError):
            os.unlink(name, dir_fd=self.dirs[area])
            os.fsync(self.dirs[area])

    def names(self, area: str) -> list[str]:
        return sorted(
            entry[:-5] for entry in os.listdir(self.dirs[area])
            if entry.endswith(".json") and TASK_NAME.fullmatch(entry[:-5])
        )

    @contextmanager
    def lock(self, name: str, *, exclusive: bool) -> Iterator[None]:
        """Hold a stable flock. The lock file is never replaced or removed."""
        directory = self.dirs["locks"]
        entry = f"{name}.lock"
        require_private(state_path("locks", entry))
        try:
            fd = os.open(
                entry, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=directory,
            )
        except OSError:
            die("local lock is not usable")
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                die("local lock is not usable")
            fcntl.flock(fd, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
            held = os.fstat(fd)
            try:
                same = os.stat(entry, dir_fd=directory, follow_symlinks=False)
            except OSError:
                same = None
            if same is None or (same.st_dev, same.st_ino) != (held.st_dev, held.st_ino):
                die("local lock was replaced")
            yield
        finally:
            os.close(fd)


def descend(opened: ExitStack, parent: int, name: str, *, create: bool) -> int:
    try:
        fd = os.open(name, DIRECTORY_FLAGS, dir_fd=parent)
    except FileNotFoundError:
        if not create:
            raise
        with suppress(FileExistsError):
            os.mkdir(name, 0o700, dir_fd=parent)
            os.fsync(parent)
        fd = os.open(name, DIRECTORY_FLAGS, dir_fd=parent)
    opened.callback(os.close, fd)
    return fd


@contextmanager
def open_store(root: int, *, create: bool) -> Iterator[Store | None]:
    """Open the state folders without following links; None if absent."""
    with ExitStack() as opened:
        store = None
        try:
            state = descend(
                opened, descend(opened, root, ".opencode", create=create),
                "issue-tracking", create=create,
            )
            store = Store({
                "": state,
                "tasks": descend(opened, state, "tasks", create=create),
                "locks": descend(opened, state, "locks", create=create),
            })
        except FileNotFoundError:
            pass
        except OSError:
            die("local state is not usable")
        yield store


def valid_approval(record: dict[str, object], cid: str) -> bool:
    return (
        record.keys() == APPROVAL_KEYS and type(record["version"]) is int
        and record["version"] == RECORD_VERSION and record["kind"] == "approval"
        and record["checkout_id"] == cid and is_str(record["generation"], GENERATION)
        and record["host"] == HOST and is_int(record["repo_id"])
        and is_str(record["repo"], NAME) and one_of(record["visibility"], VISIBILITIES)
        and is_str(record["login"], LOGIN) and isinstance(record["approved_at"], str)
    )


def load_approval(store: Store, root: int) -> dict[str, object]:
    record = store.read("", "approval.json")
    if record is None:
        die(NOT_APPROVED)
    if not valid_approval(record, checkout_id(root)):
        die("approval record is not valid; ask the user to run approve")
    return record


class Context(NamedTuple):
    root: int
    store: Store
    approval: dict[str, object]
    paths: tuple[str, ...]


@contextmanager
def operation(root: int, *paths: str, exclusive: bool = False) -> Iterator[Context]:
    """Take the checkout-wide lock, then load the approval it protects."""
    paths = POST_PATHS + paths
    with open_store(root, create=False) as store:
        if store is None:
            die(NOT_APPROVED)
        require_private(*paths)
        with store.lock(CHECKOUT_LOCK, exclusive=exclusive):
            yield Context(root, store, load_approval(store, root), paths)


class Scope(NamedTuple):
    checkout: str
    host: str
    repo: int
    login: str
    generation: str
    task: str
    binding: str
    issue: int | str
    issue_id: int | str

    @property
    def mode(self) -> str:
        return self.binding.partition("/")[0]

    def unbound(self) -> "Scope":
        return self._replace(binding="unbound", issue="", issue_id="")


def new_scope(ctx: Context, task: str) -> Scope:
    approval = ctx.approval
    return Scope(
        approval["checkout_id"], HOST, approval["repo_id"], approval["login"],
        approval["generation"], task, "unbound", "", "",
    )


def new_task(cid: str, task: str, scope: Scope | None = None) -> dict[str, object]:
    return {
        "version": TASK_VERSION, "kind": "current" if scope else "revoked",
        "checkout_id": cid, "task": task, "scope": list(scope) if scope else None,
        "binding_id": None, "body": None, "body_op": None, "pending": None,
        "basis": None, "receipts": {}, "prior": [],
    }


def valid_scope(value: object, cid: str, task: str) -> bool:
    if not isinstance(value, list) or len(value) != len(Scope._fields):
        return False
    scope = Scope(*value)
    if not (
        scope.checkout == cid and scope.task == task and scope.host == HOST
        and is_int(scope.repo) and is_str(scope.login, LOGIN)
        and is_str(scope.generation, GENERATION) and isinstance(scope.binding, str)
    ):
        return False
    if scope.binding == "unbound":
        return scope.issue == scope.issue_id == ""
    mode, _, ident = scope.binding.partition("/")
    return (
        mode in ALLOWED
        and is_str(ident, CHECKOUT_ID if mode == "managed" else GENERATION)
        and is_int(scope.issue) and is_int(scope.issue_id)
    )


def digest(fields_to_hash: Iterable[str | int]) -> str:
    hashed = hashlib.sha256()
    for field in fields_to_hash:
        data = str(field).encode("utf-8")
        hashed.update(str(len(data)).encode("ascii") + b":" + data)
    return hashed.hexdigest()


def operation_id(scope: Scope, operation: str, event: str) -> str:
    return digest(("fleet-issue-op-v1", *scope, operation, event))


def payload_id(
    intent: dict[str, object], title: str = "", body: str = "", reason: str = "",
) -> str:
    op, event = intent["operation"], intent["event"]
    return digest((
        "fleet-issue-payload-v1", *intent["scope"], op, event, title, body,
        event if op == "tick" else "", "closed" if op == "close" else "", reason,
    ))


def marker(intent: dict[str, object]) -> str:
    task = Scope(*intent["scope"]).task
    op = intent["operation"]
    prefix = f"fleet-issue v=1 task={task}" if op == "open" else (
        f"fleet-event v=1 task={task} op={op}"
    )
    return (
        f"<!-- {prefix} op_id={intent['op_id']} payload_sha={intent['payload_sha']} -->"
    )


def creation_line(record: dict[str, object]) -> str:
    return marker(record["receipts"][record["binding_id"]])


def suffix(creation: str, event: str = "") -> str:
    return f"\n\n{creation}\n{event}" if event else f"\n\n{creation}"


def valid_intent(intent: object, cid: str, task: str) -> bool:
    if not isinstance(intent, dict) or not INTENT_KEYS <= intent.keys():
        return False
    scope, op, event, op_id, payload = (intent[key] for key in (
        "scope", "operation", "event", "op_id", "payload_sha",
    ))
    if not (
        valid_scope(scope, cid, task) and is_str(event, EVENT)
        and is_str(payload, CHECKOUT_ID) and is_str(op_id, CHECKOUT_ID)
    ):
        return False
    target = Scope(*scope)
    if op == "open":
        allowed = target.mode == "unbound" and event == "create"
    else:
        allowed = (
            target.mode in ALLOWED and op != "closes-line"
            and one_of(op, ALLOWED[target.mode]) and (op != "close" or event == "close")
        )
    return allowed and op_id == operation_id(target, op, event)


def placement(event: str) -> tuple[str, tuple[str, ...]]:
    """Side and ordered parent candidates for a comment event (S7 table)."""
    number = r"[1-9][0-9]*"
    if found := re.fullmatch(rf"decision-({number})", event):
        return "right", (f"critique-{found[1]}",)
    if re.fullmatch(rf"batch-{number}|step-{EVENT.pattern}", event):
        return "right", ("breakdown",)
    if found := re.fullmatch(rf"(?:escalation|stuck)-({EVENT.pattern})", event):
        return "right", (f"step-{found[1]}", "breakdown")
    return "left", ()


def valid_envelope(head: object, tail: object) -> bool:
    return (
        isinstance(head, str) and isinstance(tail, str) and head.endswith("\n\n")
        and tail.startswith(TAIL_START)
        and all(len(part.encode("utf-8")) <= MAX_ENVELOPE for part in (head, tail))
        and not any(PROTOCOL_MARKER.search(part) for part in (head, tail))
    )


def valid_parent(basis: object, event: str) -> bool:
    _, candidates = placement(event)
    if not isinstance(basis, list) or len(basis) != 2:  # noqa: PLR2004 - parent, ID.
        return False
    parent, ident = basis
    if not candidates:
        return basis == [None, None]
    if parent not in candidates:
        return False
    if ident is None:
        return parent == candidates[-1]
    return is_int(ident) and ident <= MAX_LINKED_ID


def valid_update_basis(basis: object) -> bool:
    if not isinstance(basis, list) or len(basis) not in {2, 3}:
        return False
    ticks = basis[-1]
    if not isinstance(ticks, list) or not all(is_str(step, EVENT) for step in ticks):
        return False
    if len(basis) == 2:  # noqa: PLR2004 - legacy attribution line and ticks.
        return isinstance(basis[0], str)
    return valid_envelope(basis[0], basis[1])


def valid_basis(basis: object, op: str, event: str) -> bool:
    """Accept the S7 shapes and, for old records, exactly the legacy ones."""
    if op == "open":
        return basis is None or (
            isinstance(basis, list) and len(basis) == 2  # noqa: PLR2004
            and valid_envelope(*basis)
        )
    if op == "comment":
        return basis is None or valid_parent(basis, event)
    if op == "update":
        return valid_update_basis(basis)
    return basis is None


def legacy_basis(op: str, basis: object) -> bool:
    return basis is None if op in {"open", "comment"} else (
        op == "update" and isinstance(basis, list) and len(basis) == 2  # noqa: PLR2004
    )


def valid_receipt(receipt: dict[str, object]) -> bool:
    op, event = receipt["operation"], receipt["event"]
    if receipt.get("status") == "abandoned":
        return receipt.keys() == INTENT_KEYS | {"status", "expected", "basis"} and (
            isinstance(receipt["expected"], dict)
            and valid_basis(receipt["basis"], op, event)
        )
    keys = INTENT_KEYS | {"status", "basis"}
    if receipt.get("status") != "confirmed" or not valid_basis(
        receipt.get("basis"), op, event,
    ):
        return False
    if op == "comment":
        return receipt.keys() == keys | {"comment_id"} and is_int(receipt["comment_id"])
    if op == "open":
        return receipt.keys() == keys | {"issue", "issue_id", "title"} and (
            is_int(receipt["issue"]) and is_int(receipt["issue_id"])
            and isinstance(receipt["title"], str)
        )
    return receipt.keys() == keys


def valid_expectation(intent: dict[str, object], creation: str) -> bool:
    op, expected = intent["operation"], intent["expected"]
    scope = Scope(*intent["scope"])
    if not isinstance(expected, dict) or expected.get("author") != scope.login:
        return False
    body = expected.get("body")
    keys = {"author", "body"}
    title, state, reason = (
        expected.get(key) for key in ("title", "state", "state_reason")
    )
    if op != "comment":
        keys |= {"title", "state"}
        if not isinstance(title, str) or not one_of(state, ISSUE_STATES):
            return False
    if op not in {"comment", "open"}:
        keys.add("state_reason")
    if expected.keys() != keys or not isinstance(body, str):
        return False
    if op == "close":
        return state == "closed" and one_of(reason, CLOSE_REASONS) and (
            body.split("\n").count(creation) == 1
            and intent["payload_sha"] == payload_id(intent, reason=reason)
        )
    rendered = suffix(creation, marker(intent)) if op in {"update", "tick"} else (
        suffix(marker(intent))
    )
    human = body.removesuffix(rendered)
    payload = payload_id(intent, title if op == "open" else "", human)
    return (
        human != body and not PROTOCOL_MARKER.search(human)
        and (op != "open" or state == "open")
        and (reason is None or one_of(reason, STATE_REASONS))
        and intent["payload_sha"] == payload
    )


def valid_pending(record: dict[str, object], creation: str) -> bool:
    pending = record["pending"]
    if pending is None:
        return record["basis"] is None
    return (
        valid_intent(pending, record["checkout_id"], record["task"])
        and pending.keys() == INTENT_KEYS | {"expected"}
        and pending["scope"] == record["scope"]
        and pending["op_id"] not in record["receipts"]
        and valid_basis(record["basis"], pending["operation"], pending["event"])
        and valid_expectation(pending, creation)
        and (pending["operation"] != "close"
             or pending["expected"]["body"] == record["body"])
    )


def valid_history(record: dict[str, object], target: Scope) -> bool:
    scopes = {target, *(Scope(*prior) for prior in record["prior"])}
    scopes.update(scope.unbound() for scope in tuple(scopes) if scope.mode == "managed")
    receipts = record["receipts"]
    for ident, receipt in receipts.items():
        if not (
            valid_intent(receipt, target.checkout, target.task)
            and receipt["op_id"] == ident
            and valid_receipt(receipt) and Scope(*receipt["scope"]) in scopes
        ):
            return False
    for receipt in receipts.values():
        if receipt["status"] != "abandoned":
            continue
        scope = Scope(*receipt["scope"])
        creation = ""
        if scope.mode == "managed":
            origin = receipts.get(scope.binding.partition("/")[2])
            if origin is None or (origin["status"], origin["operation"]) != (
                "confirmed", "open",
            ):
                return False
            creation = marker(origin)
        if not valid_expectation(receipt, creation):
            return False
    return (
        target.mode != "unbound" or record["pending"] is not None
        or operation_id(target, "open", "create") in receipts
    )


def valid_managed(record: dict[str, object], target: Scope) -> bool:
    binding_id, body, body_op = (record[k] for k in ("binding_id", "body", "body_op"))
    if not (
        isinstance(body, str) and is_str(body_op, CHECKOUT_ID)
        and binding_id == target.binding.partition("/")[2]
    ):
        return False
    receipts = record["receipts"]
    creation, latest = receipts.get(binding_id), receipts.get(body_op)
    if not creation or not latest or not (
        creation["operation"] == "open" and creation["status"] == "confirmed"
        and creation["scope"] == list(target.unbound())
        and (creation["issue"], creation["issue_id"]) == (target.issue, target.issue_id)
        and latest["status"] == "confirmed"
    ):
        return False
    line = marker(creation)
    if body_op == binding_id:
        ending = suffix(line)
        title = creation["title"]
    elif (
        latest["scope"] == record["scope"] and latest["operation"] in {"update", "tick"}
    ):
        ending = suffix(line, marker(latest))
        title = ""
    else:
        return False
    human = body.removesuffix(ending)
    return body != human and not PROTOCOL_MARKER.search(human) and (
        latest["payload_sha"] == payload_id(latest, title, human)
        and valid_pending(record, line)
    )


def valid_task(record: dict[str, object], cid: str, task: str) -> bool:
    if not (
        record.keys() == TASK_KEYS and type(record["version"]) is int
        and record["version"] == TASK_VERSION
        and one_of(record["kind"], {"current", "revoked"})
        and record["checkout_id"] == cid and record["task"] == task
        and isinstance(record["receipts"], dict) and isinstance(record["prior"], list)
        and all(valid_scope(prior, cid, task) for prior in record["prior"])
    ):
        return False
    scope = record["scope"]
    if scope is None:
        return record == new_task(cid, task)
    if not valid_scope(scope, cid, task):
        return False
    target = Scope(*scope)
    if not valid_history(record, target):
        return False
    if target.mode == "managed":
        return valid_managed(record, target)
    return (
        record["binding_id"] == (target.binding.partition("/")[2] or None)
        and record["body"] is None and record["body_op"] is None
        and valid_pending(record, "")
    )


def read_task(
    store: Store, task: str, cid: str, *, lenient: bool = False,
) -> dict[str, object] | None:
    record = store.read("tasks", f"{task}.json", lenient=lenient)
    if record is not None and not valid_task(record, cid, task):
        if lenient:
            return None
        die("local task record is not valid")
    return record


def active(ctx: Context, record: dict[str, object]) -> bool:
    return record["kind"] == "current" and Scope(*record["scope"]).unbound() == (
        new_scope(ctx, record["task"])
    )


def bound(
    ctx: Context, record: dict[str, object] | None, issue: int | None, op: str,
) -> Scope:
    if record is None or not active(ctx, record):
        die(NO_CONSENT)
    scope = Scope(*record["scope"])
    if (
        (issue is not None and scope.issue != issue)
        or op not in ALLOWED.get(scope.mode, ())
    ):
        die(NO_CONSENT)
    return scope


def managed_task(ctx: Context, issue: int) -> str:
    """Find the one current managed grant for an issue number."""
    found = []
    for task in ctx.store.names("tasks"):
        record = read_task(ctx.store, task, ctx.approval["checkout_id"], lenient=True)
        if record is not None and active(ctx, record):
            scope = Scope(*record["scope"])
            if scope.mode == "managed" and scope.issue == issue:
                found.append(task)
    if len(found) != 1:
        die(NO_CONSENT)
    return found[0]


def gate(ctx: Context) -> str:
    """Live, pinned, fail-closed checks. Run after every wait and before each write."""
    refuse_overrides()
    approval = ctx.approval
    if origin_repo().casefold() != str(approval["repo"]).casefold():
        die("origin changed since approval; ask the user to approve again")
    if ctx.store.read("", "approval.json") != approval:
        die("approval changed; ask the user to check")
    live = fetch(f"repos/{approval['repo']}", parse_repo)
    pinned = (approval["repo_id"], approval["repo"], approval["visibility"])
    if (live.ident, live.name, live.visibility) != pinned:
        die("the repository changed since approval")
    if not live.issues:
        die("issues are disabled for this repository")
    if fetch("user", parse_login) != approval["login"]:
        die("the GitHub login changed since approval")
    # Read last, so the text checked is the denylist in force at the write.
    return read_denylist(ctx.root)


def issue_path(repo: int, number: int | str = "") -> str:
    path = f"repositories/{repo}/issues"
    return f"{path}/{number}" if number != "" else path


def exact_target(obj: object, scope: Scope, creation: str = "") -> Issue:
    issue = parse_issue(obj)
    if (issue.number, issue.ident) != (scope.issue, scope.issue_id):
        reject()
    if creation and (
        issue.author != scope.login or issue.body is None
        or issue.body.split("\n").count(creation) != 1
    ):
        reject()
    return issue


def fetch_issue(
    record: dict[str, object], scope: Scope, *, require_open: bool = False,
) -> Issue:
    creation = creation_line(record) if scope.mode == "managed" else ""
    issue = fetch(
        issue_path(scope.repo, scope.issue),
        lambda obj: exact_target(obj, scope, creation),
    )
    if require_open and issue.state != "open":
        die("the issue is closed; leaving it alone")
    return issue


HEADER = re.compile(rb"([!#$%&'*+\-.^_`|~0-9A-Za-z]+):([\t\x20-\x7e\x80-\xff]*)")
LINK = re.compile(rb'[ \t]*<([^<>\s]+)>[ \t]*;[ \t]*rel="([a-z]+)"[ \t]*')


def next_page(links: list[bytes], expected: str) -> bool:
    relations = set()
    expected_path, _, expected_query = expected.encode("ascii").partition(b"?")
    expected_keys = sorted(expected_query.split(b"&"))
    for header in links:
        position = 0
        while True:
            link = LINK.match(header, position)
            if link is None or link[2] in relations:
                reject()
            relations.add(link[2])
            if link[2] == b"next":
                route, sep, query = link[1].partition(b"?")
                if (
                    route != b"https://api.github.com/" + expected_path or not sep
                    or sorted(query.split(b"&")) != expected_keys
                ):
                    reject()
            position = link.end()
            if position == len(header):
                break
            if header[position:position + 1] != b",":
                reject()
            position += 1
    return b"next" in relations


def parse_page(data: bytes, expected: str) -> tuple[list[object], bool]:
    newline = b"\r\n" if data.split(b"\n", 1)[0].endswith(b"\r") else b"\n"
    header, sep, body = data.partition(newline * 2)
    status, *lines = header.split(newline)
    if not sep or not re.fullmatch(
        rb"HTTP/(?:1\.[01]|2(?:\.0)?|3(?:\.0)?) 200(?: [ -~]*)?", status,
    ):
        reject()
    links = []
    for line in lines:
        match = HEADER.fullmatch(line)
        if match is None:
            reject()
        if match[1].lower() == b"link":
            links.append(match[2])
    entries = parse_json(body)
    if not isinstance(entries, list) or len(entries) > PAGE_SIZE:
        reject()
    return entries, next_page(links, expected)


def pages(path: str, params: str) -> Iterator[object]:
    prefix = f"{path}?{params}per_page={PAGE_SIZE}&page="
    for page in range(1, MAX_PAGES + 1):
        entries, more = parse_page(
            api(f"{prefix}{page}", include=True), f"{prefix}{page + 1}",
        )
        yield from entries
        if not more:
            return
    reject()


class Proof(NamedTuple):
    issue: int
    issue_id: int
    comment_id: int | None = None


def exact_result(obj: object, intent: dict[str, object]) -> Proof:
    op, expected = intent["operation"], intent["expected"]
    scope = Scope(*intent["scope"])
    if op == "comment":
        comment = parse_comment(obj)
        if (comment.author, comment.body) != (expected["author"], expected["body"]):
            reject()
        return Proof(scope.issue, scope.issue_id, comment.ident)
    issue = parse_issue(obj) if op == "open" else exact_target(obj, scope)
    if (
        (issue.author, issue.title, issue.body, issue.state)
        != (expected["author"], expected["title"], expected["body"], expected["state"])
        or (op != "open" and issue.state_reason != expected["state_reason"])
    ):
        reject()
    return Proof(issue.number, issue.ident)


def find_result(record: dict[str, object]) -> Proof:
    intent = record["pending"]
    scope = Scope(*intent["scope"])
    op = intent["operation"]
    path = issue_path(scope.repo, scope.issue)
    if op not in {"open", "comment"}:
        return exact_result(parse_json(api(path)), intent)
    if op == "comment":
        creation = creation_line(record) if scope.mode == "managed" else ""
        exact_target(parse_json(api(path)), scope, creation)
        entries = pages(f"{path}/comments", "")
    else:
        entries = pages(path, "state=all&sort=created&direction=asc&")
    seen_ids = set()
    seen_numbers = set()
    candidates = []
    token = re.compile(
        rf"{PROTOCOL_MARKER.pattern}[^\n]*\bop_id={intent['op_id']}(?![0-9A-Fa-f])",
    )
    for obj in entries:
        if op == "comment":
            item = parse_comment(obj)
        else:
            item = parse_issue(obj, allow_pr=True)
            if item.number in seen_numbers:
                reject()
            seen_numbers.add(item.number)
        if item.ident in seen_ids:
            reject()
        seen_ids.add(item.ident)
        if item.body is not None and token.search(item.body):
            candidates.append(obj)
    if len(candidates) != 1:
        reject()
    return exact_result(candidates[0], intent)


def finish(
    record: dict[str, object], proof: Proof | None, *, grant: bool,
) -> dict[str, object]:
    intent = record["pending"]
    receipt = {key: intent[key] for key in INTENT_KEYS}
    op, ident = receipt["operation"], receipt["op_id"]
    receipt["basis"] = record["basis"]
    result = {**record, "pending": None, "basis": None}
    if proof is None:
        receipt.update(status="abandoned", expected=intent["expected"])
    else:
        receipt["status"] = "confirmed"
        if not grant:
            result["kind"] = "revoked"
        if op == "open":
            receipt.update(
                issue=proof.issue, issue_id=proof.issue_id,
                title=intent["expected"]["title"],
            )
            if grant:
                scope = Scope(*receipt["scope"])._replace(
                    binding=f"managed/{ident}", issue=proof.issue,
                    issue_id=proof.issue_id,
                )
                result.update(scope=list(scope), binding_id=ident)
        if op == "comment":
            receipt["comment_id"] = proof.comment_id
        if grant and op in {"open", "update", "tick"}:
            result.update(body=intent["expected"]["body"], body_op=ident)
    result["receipts"] = {**record["receipts"], ident: receipt}
    return result


def save(
    store: Store, record: dict[str, object], *, temporary: str | None = None,
) -> None:
    store.write("tasks", f"{record['task']}.json", record, temporary=temporary)


def save_result(
    ctx: Context, record: dict[str, object], proof: Proof,
    *, temporary: str | None = None,
) -> dict[str, object]:
    result = finish(record, proof, grant=active(ctx, record))
    try:
        save(ctx.store, result, temporary=temporary)
    except (OSError, Refused):
        die(UNCONFIRMED)
    return result


def reconcile(
    ctx: Context, record: dict[str, object], *, temporary: str | None = None,
) -> dict[str, object]:
    try:
        gate(ctx)
        proof = find_result(record)
    except (Rejected, Refused):
        die(UNCONFIRMED)
    return save_result(ctx, record, proof, temporary=temporary)


def prepare(
    ctx: Context,
    task: str,
    early: Callable[[dict[str, object] | None], None] | None = None,
) -> tuple[dict[str, object] | None, dict[str, object] | None]:
    """Reconcile a pending record; `early` may refuse before any remote read."""
    record = read_task(ctx.store, task, ctx.approval["checkout_id"])
    pending = record["pending"] if record is not None else None
    if pending is not None and not active(ctx, record):
        die("this task has unresolved historical evidence; ask the user to run resolve")
    if early is not None:
        early(record)
    if pending is None:
        gate(ctx)
        return record, None
    record = reconcile(ctx, record)
    if early is not None:
        early(record)
    gate(ctx)
    return record, pending


def read_input(root: int, field: str, *parts: str) -> str:
    # Callers construct paths from fixed components and validated identifiers.
    try:
        with ExitStack() as opened:
            parent = root
            for part in parts[:-1]:
                parent = os.open(part, DIRECTORY_FLAGS, dir_fd=parent)
                opened.callback(os.close, parent)
            fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                         dir_fd=parent)
            opened.callback(os.close, fd)
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode):
                die(f"{field} must be a regular file")
            if info.st_size > INPUT_CAP:
                die(f"{field} exceeds 64 KiB")
            data = bytearray()
            while chunk := os.read(fd, INPUT_CAP + 1 - len(data)):
                data.extend(chunk)
                if len(data) > INPUT_CAP:
                    die(f"{field} exceeds 64 KiB")
        if b"\0" in data:
            die(f"{field} contains NUL")
        return data.decode("utf-8")
    except OSError:
        die(f"cannot read {field}")
    except UnicodeDecodeError:
        die(f"{field} is not UTF-8")


def read_denylist(root: int) -> str:
    return read_input(root, "denylist", ".opencode", "issue-denylist.txt")


class Persona(NamedTuple):
    actor: str
    model: str  # The displayed value.
    poster: str  # Empty when nobody posted on the actor's behalf.


class RawPersona(NamedTuple):
    actor: str
    model: str | None
    poster: str | None
    poster_model: str | None

    def validated(self) -> Persona:
        model = validate_model(self.model)
        validate_model(self.poster_model)
        return Persona(self.actor, model, self.poster or "")


def read_model(root: int, actor: str) -> str | None:
    # The model comes from the agent's own file, never from what an agent claims.
    text = read_input(root, "actor file", ".opencode", "agents", f"{actor}.md")
    for line in text.split("\n"):
        if line.startswith("model:"):
            return line[6:]
    return None


def validate_model(raw: str | None) -> str:
    value = (raw or "").lstrip(" \t").rstrip(" \t\r")
    if not value:
        return "model not set"
    if MODEL.fullmatch(value) is None:
        die("invalid model identifier")
    return value


def attribution(root: int, actor: str, poster: str | None) -> RawPersona:
    if poster == actor:
        poster = None
    return RawPersona(
        actor, read_model(root, actor), poster,
        read_model(root, poster) if poster is not None else None,
    )


def check_raw(texts: Iterable[str | None], denylist: str) -> None:
    for text in texts:
        if text is not None:
            check_text(text, denylist, outbound=False)


def preview(  # noqa: PLR0913, PLR0917 - one pre-authority content check.
    persona: Persona, display: str, side: str, draft: str,
    title: str, denylist: str,
) -> None:
    """S4 before any authority check, on the text as it will be laid out."""
    repo = origin_repo()
    if title:
        check_text(title, denylist)
    head, tail = envelope(repo, persona, display, side, [None, None])
    check_post(
        head + draft + tail, denylist,
        Evidence(draft, repo if head.startswith("<img ") else "", tail),
    )


def text_length(text: str) -> int:
    return len(os.fsencode(text)) if ASCII_LOCALE else len(text)


def identity() -> list[str]:
    values = [
        os.environ.get(key, "")
        for key in ("USER", "USERNAME", "LOGNAME", "HOSTNAME", "COMPUTERNAME")
    ]
    for key in ("HOME", "USERPROFILE"):
        values.append(re.split(r"[/\\]", os.environ.get(key, ""))[-1])
    try:
        values.append(os.getlogin())
    except OSError as error:
        if error.errno not in {errno.ENXIO, errno.ENOTTY, errno.ENOENT}:
            die("cannot read local identity")
    try:
        values.append(pwd.getpwuid(os.geteuid()).pw_name)
    except KeyError:
        pass
    except OSError:
        die("cannot read local identity")
    try:
        values.append(socket.gethostname())
    except OSError:
        die("cannot read local identity")
    for key in ("user.name", "user.email"):
        try:
            result = run(["git", "config", key], capture=True, capture_error=True)
            if result.returncode == 1 and not result.stdout and not result.stderr:
                continue  # Unset key, not a failed config read.
            if result.returncode or b"\0" in result.stdout:
                die("cannot read local identity")
            values.append(result.stdout.decode("utf-8"))
        except (OSError, UnicodeDecodeError):
            die("cannot read local identity")
    terms = sorted(set("\n".join(values).split("\n")), key=os.fsencode)
    return [term.removesuffix("\r").casefold() for term in terms]


def report_hits(reason: str, lines: Iterator[int]) -> bool:
    hits = " ".join(map(str, islice(lines, MAX_HITS)))
    if hits:
        print(f"issue.sh: BLOCKED: {reason} (line {hits})", file=sys.stderr)
    return bool(hits)


def report_matches(reason: str, text: str, pattern: str) -> bool:
    regex = re.compile(pattern, re.ASCII)
    return report_hits(
        reason, (n for n, line in enumerate(text.split("\n"), 1) if regex.search(line)),
    )


def privacy_rules(
    text: str, paths: str,
) -> Iterator[tuple[str, str, str]]:
    for pattern in PATH_RULES:
        yield ABSOLUTE_PATH, paths, pattern
    for reason, pattern in TEXT_RULES:
        yield reason, text, pattern

    yield "IP address", text, IPV4
    yield "IP or hardware address", text, IPV6_OR_HARDWARE
    credentials = normalize("NFKC", text).translate(CREDENTIAL_LOOKALIKES)
    for pattern in CREDENTIAL_RULES:
        yield "credential", credentials, pattern

    who = text.casefold()
    for term in identity():
        if term and term not in GENERIC_IDENTITIES:
            # Unicode letters/digits join words; underscore, hyphen and dot split them.
            pattern = rf"(?u:(?<![^\W_]){re.escape(term)}(?![^\W_]))"
            yield "name of this user or machine", who, pattern


def unicode_path_lines(paths: str) -> Iterator[int]:
    for number, line in enumerate(paths.split("\n"), 1):
        if line.isascii():
            continue
        for match in PATH_TOKEN.finditer(line):
            token = match[0]
            if not token.isascii() and any(sep in token for sep in PATH_SEPARATORS):
                yield number
                break


def check_text(text: str, denylist: str, *, outbound: bool = True) -> None:
    if outbound and text_length(text) > MAX_TEXT:
        die("text is too long for GitHub")
    # Report every matching rule, even if two rules flag the same line.
    blocked = False
    # Not paths: the scheme of a web link, and closing HTML tags.
    paths = re.sub(r"</[A-Za-z][A-Za-z0-9]*>", "", re.sub(r"https?://", "", text))
    for reason, subject, pattern in privacy_rules(text, paths):
        blocked |= report_matches(reason, subject, pattern)
    blocked |= report_hits(ABSOLUTE_PATH, unicode_path_lines(paths))

    folded = text.casefold()
    for line in denylist.split("\n"):
        term = line.removesuffix("\r")
        if term and not term.startswith("#"):
            blocked |= report_matches(
                "term on the project denylist", folded, re.escape(term.casefold()),
            )
    if blocked:
        die("nothing was posted; rewrite the text and try again")


class Evidence(NamedTuple):
    """What a final privacy hit can be traced to in the rendered post."""

    draft: str
    header: str  # owner/name when an image link was rendered, else empty.
    footer: str


def check_post(
    text: str, denylist: str, evidence: Evidence | None,
) -> None:
    """Final S4. A denylist term found only in generated bytes fails the post."""
    if evidence is None:
        check_text(text, denylist)
        return
    terms = [
        line.removesuffix("\r") for line in denylist.split("\n")
        if line.removesuffix("\r") and not line.startswith("#")
    ]
    draft = evidence.draft.casefold()
    owned = [term for term in terms if term.casefold() in draft]
    check_text(text, "\n".join(owned))
    folded = text.casefold()
    generated = [
        term.casefold() for term in terms if term not in owned
        and term.casefold() in folded
    ]
    if not generated:
        return
    if any(term in evidence.header.casefold() for term in generated):
        die(HEADER_HIT)
    if any(term in evidence.footer.casefold() for term in generated):
        die(FOOTER_HIT)
    die(GENERATED_HIT)


def read_draft(root: int, task: str, field: str, filename: str) -> str:
    return read_input(root, field, *draft_path(task, filename).split("/"))


def normalize_draft(raw: str, field: str) -> str:
    text = raw.replace("\r\n", "\n").rstrip("\n")
    if not text:
        die(f"{field} is empty")
    if PROTOCOL_MARKER.search(text):
        die("draft supplies a protocol marker")
    return text


def tick_step(body: str, step: str) -> tuple[str, int]:
    return re.subn(
        rf"^- \[[ x]\] \*\*{step}\*\*", f"- [x] **{step}**", body, flags=re.MULTILINE,
    )


def task_lock(task: str) -> str:
    return f"task-{task}"


def task_paths(task: str) -> tuple[str, str]:
    return (
        state_path("tasks", f"{task}.json"),
        state_path("locks", f"{task_lock(task)}.lock"),
    )


def draft_path(task: str, filename: str) -> str:
    return f".opencode/plan/{task}.issue/{filename}"


@contextmanager
def mutation(root: int, task: str, *drafts: str) -> Iterator[Context]:
    """Shared checkout lock, then this task's lock; both held to the end."""
    with (
        operation(root, *task_paths(task), *drafts) as ctx,
        ctx.store.lock(task_lock(task), exclusive=True),
    ):
        yield ctx


def ask(prompt: str) -> str:
    sys.stdout.write(prompt)
    sys.stdout.flush()
    return sys.stdin.readline(MAX_LINE + 1).rstrip("\n").strip()


def repo_summary(repo: Repo) -> str:
    return (
        f"repository: {repo.name}\nvisibility: {repo.visibility}\n"
        f"issues enabled: {'yes' if repo.issues else 'no'}\n"
    )


def check() -> None:
    refuse_overrides()
    name = origin_repo()
    repo = fetch(f"repos/{name}", parse_repo)
    if not repo.issues:
        die("issues are disabled for this repository")
    try:
        fetch("user", parse_login)
    except Refused:
        die("cannot verify the current GitHub login")
    print(f"repo={repo.name} visibility={repo.visibility} issues_enabled={repo.issues}")


def approve(root: int) -> None:
    require_terminal()
    refuse_overrides()
    name = origin_repo()
    temporary = temp_name("approval.json")
    paths = (APPROVAL_FILE, CHECKOUT_LOCK_FILE, state_path("", temporary))
    require_private(*paths)
    repo = fetch(f"repos/{name}", parse_repo)
    login = fetch("user", parse_login)
    print(repo_summary(repo) + f"login: {login}")
    if not repo.issues:
        die("issues are disabled for this repository")
    if ask(f"Type the repository name ({repo.name}) to approve: ") != repo.name:
        die("not approved")
    require_private(*paths)
    cid = checkout_id(root)
    with open_store(root, create=True) as store:
        if store is None:
            die("local state is not usable")
        with store.lock(CHECKOUT_LOCK, exclusive=True):
            store.write("", "approval.json", {
                "version": RECORD_VERSION, "kind": "approval", "checkout_id": cid,
                "generation": secrets.token_hex(16), "host": HOST,
                "repo_id": repo.ident, "repo": repo.name,
                "visibility": repo.visibility, "login": login, "approved_at": stamp(),
            }, temporary=temporary)
    print("approved")


def enroll(root: int, task: str, issue: str) -> None:
    slug("task", task)
    number(issue)
    require_terminal()
    with (
        operation(root, *task_paths(task), exclusive=True) as ctx,
        ctx.store.lock(task_lock(task), exclusive=True),
    ):
        old, _ = prepare(ctx, task)
        if old is not None and active(ctx, old):
            die("this task already has consent; revoke it first")
        remote = fetch(issue_path(ctx.approval["repo_id"], int(issue)), parse_issue)
        if remote.number != int(issue):
            die(BAD_RESPONSE)
        if any(category(char) in {"Cc", "Cf", "Zl", "Zp"} for char in remote.title):
            die("issue title contains unsafe terminal characters")
        sys.stdout.buffer.write(
            f"Issue number: [#{remote.number}]\nIssue title: ".encode()
            + encode(remote.title) + b"\n",
        )
        if ask("Type the issue number to allow comments: ") != issue:
            die("not enrolled")
        binding_id = secrets.token_hex(16)
        scope = new_scope(ctx, task)._replace(
            binding=f"comment-only/{binding_id}", issue=remote.number,
            issue_id=remote.ident,
        )
        record = new_task(scope.checkout, task, scope)
        record["binding_id"] = binding_id
        if old is not None:
            record["receipts"] = old["receipts"]
            record["prior"] = old["prior"] + ([old["scope"]] if old["scope"] else [])
        gate(ctx)
        require_private(*ctx.paths)
        save(ctx.store, record)
    print("enrolled")


def revoke(root: int, *args: str) -> None:
    if len(args) > 1:
        usage()
    for task in args:
        slug("task", task)
    require_terminal()
    paths = (CHECKOUT_LOCK_FILE, *task_paths(args[0])) if args else (
        CHECKOUT_LOCK_FILE, APPROVAL_FILE,
    )
    require_private(*paths)
    cid = checkout_id(root)
    with open_store(root, create=True) as store:
        if store is None:
            die("local state is not usable")
        with store.lock(CHECKOUT_LOCK, exclusive=True):
            tasks = list(args) if args else store.names("tasks")
            temporaries = {task: temp_name(f"{task}.json") for task in tasks}
            require_private(*paths, *(
                path for task in tasks
                for path in (*task_paths(task), state_path("tasks", temporaries[task]))
            ))
            if not args:
                store.remove("", "approval.json")
            for task in tasks:
                with store.lock(task_lock(task), exclusive=True):
                    record = read_task(store, task, cid)
                    save(
                        store, {**(record or new_task(cid, task)), "kind": "revoked"},
                        temporary=temporaries[task],
                    )
    print("revoked")


def resolve(root: int, task: str, decision: str) -> None:
    require_terminal()
    slug("task", task)
    if decision not in {"confirm", "abandon"}:
        usage()
    paths = task_paths(task) + (
        POST_PATHS if decision == "confirm" else (CHECKOUT_LOCK_FILE,)
    )
    require_private(*paths)
    with open_store(root, create=False) as store:
        if store is None:
            die("no pending intent for this task")
        with (
            store.lock(CHECKOUT_LOCK, exclusive=True),
            store.lock(task_lock(task), exclusive=True),
        ):
            record = read_task(store, task, checkout_id(root))
            if record is None or record["pending"] is None:
                die("no pending intent for this task")
            if decision == "abandon":
                save(store, finish(record, None, grant=False))
            else:
                ctx = Context(root, store, load_approval(store, root), paths)
                scope = Scope(*record["pending"]["scope"])
                if (scope.repo, scope.login) != (
                    ctx.approval["repo_id"], ctx.approval["login"],
                ):
                    die("pending intent belongs to a different repository or login")
                reconcile(ctx, record)
    print("confirmed" if decision == "confirm" else "abandoned")


class Event(NamedTuple):
    op: str
    event: str
    title: str = ""
    draft: str = ""
    reason: str = ""
    persona: Persona | None = None
    raws: tuple[str | None, ...] = ()
    # Update reads its draft only after the legacy refusal: (draft, raw inputs).
    load: Callable[[], tuple[str, tuple[str, ...]]] | None = None


class Rendered(NamedTuple):
    human: str
    basis: list[object] | None
    head: str
    footer: str

    def evidence(self, repo: str) -> Evidence | None:
        if not self.head:
            return None
        return Evidence(
            self.human.removeprefix(self.head).removesuffix(self.footer),
            repo if self.head.startswith("<img ") else "", self.footer,
        )


def chosen_parent(
    record: dict[str, object], scope: Scope, candidates: tuple[str, ...],
) -> list[object]:
    """Pick the parent once, from this scope's confirmed receipts only."""
    for name in candidates:
        found = record["receipts"].get(operation_id(scope, "comment", name))
        if (
            found is not None and found["status"] == "confirmed"
            and found["operation"] == "comment" and found["event"] == name
            and found["scope"] == list(scope) and is_int(found["comment_id"])
            and found["comment_id"] <= MAX_LINKED_ID
        ):
            return [name, found["comment_id"]]
    return [candidates[-1], None] if candidates else [None, None]


def envelope(
    repo: str, persona: Persona, display: str, side: str, parent: list[object],
) -> tuple[str, str]:
    image = ""
    stem = ASSETS.get(persona.actor)
    if stem is not None:
        owner, _, name = repo.partition("/")
        if not all(
            IMAGE_SEGMENT.fullmatch(part) and part not in {".", ".."}
            for part in (owner, name)
        ):
            die("the repository name cannot form an image link")
        url = (
            f"https://github.com/{owner}/{name}/raw/HEAD/"
            f".opencode/skills/issue-tracking/assets/{stem}.png"
        )
        image = (
            f'<img src="{url}" alt="{persona.actor}" width="140" align="{side}">\n\n'
        )
    parts = []
    if parent[0] is not None:
        parts.append(
            f're: <a href="#issuecomment-{parent[1]}">{parent[0]}</a>'
            if parent[1] is not None else f"re: {parent[0]}",
        )
    if persona.poster:
        parts.append(f"posted by <b>{persona.poster}</b>")
    sub = f"<sub>{' · '.join(parts)}</sub>\n" if parts else ""
    head = (
        f"{image}### {EMOJI[side]} {persona.actor.upper()} · `{display}`\n{sub}\n"
    )
    tail = (
        f'{TAIL_START}\U0001f529 <i><b>Model:</b> {persona.model}</i> · '
        f"<b>unit</b> <code>{persona.actor}</code></sub>"
    )
    if any(len(part.encode("utf-8")) > MAX_ENVELOPE for part in (head, tail)):
        die("post header or footer is too long")
    return head, tail


def current_human(record: dict[str, object]) -> str:
    """The last confirmed body without its protocol marker lines."""
    creation = creation_line(record)
    body_op = record["body_op"]
    line = "" if body_op == record["binding_id"] else marker(
        record["receipts"][body_op],
    )
    return record["body"].removesuffix(suffix(creation, line))


def refuse_legacy(record: dict[str, object]) -> None:
    if record["receipts"][record["binding_id"]]["basis"] is None:
        die(LEGACY_UPDATE)


def edit_parts(record: dict[str, object]) -> tuple[str, str, str]:
    """Validate the creation envelope and isolate the last confirmed draft."""
    refuse_legacy(record)
    head, tail = record["receipts"][record["binding_id"]]["basis"]
    human = current_human(record)
    if len(human) < len(head) + len(tail) or not (
        human.startswith(head) and human.endswith(tail)
    ):
        die(ENVELOPE_CHANGED)
    return head, human[len(head):len(human) - len(tail)], tail


def edit_basis(record: dict[str, object]) -> list[object]:
    head, _, tail = edit_parts(record)
    ticks = sorted(
        receipt["event"] for receipt in record["receipts"].values()
        if receipt["scope"] == record["scope"] and receipt["operation"] == "tick"
        and receipt["status"] == "confirmed"
    )
    return [head, tail, ticks]


def human_body(  # noqa: PLR0913 - one rendering seam for every operation.
    event: Event, record: dict[str, object], scope: Scope, repo: str,
    basis: list[object] | None, *, retry: bool = False,
) -> Rendered:
    """Render the marker-free text; `basis` is the stored choice, if any."""
    op = event.op
    if op in {"open", "comment"}:
        if op == "open":
            side, parent = "left", [None, None]
            display = "create"
        else:
            side, candidates = placement(event.event)
            parent = basis if basis is not None else chosen_parent(
                record, scope, candidates,
            )
            display = event.event
        head, tail = envelope(repo, event.persona, display, side, parent)
        return Rendered(
            head + event.draft + tail, [head, tail] if op == "open" else parent,
            head, tail,
        )
    if op == "update":
        head, tail, ticks = basis
        draft = event.draft
        for step in ticks:
            draft, matches = tick_step(draft, step)
            # Compare existing events using the render that produced their hash.
            if not retry and matches != 1:
                die("update requires exactly one checklist line per confirmed tick")
        return Rendered(head + draft + tail, basis, head, tail)
    if op == "tick":
        head, draft, tail = edit_parts(record)
        draft, matches = tick_step(draft, event.event)
        if matches == 0:
            die(f"no checklist line for step {event.event}")
        if matches > 1:
            die("checklist step ID is ambiguous")
        return Rendered(head + draft + tail, None, head, tail)
    return Rendered("", None, "", "")


def make_intent(  # noqa: PLR0913, PLR0917 - one seam per operation.
    record: dict[str, object], scope: Scope, event: Event, remote: Issue | None,
    repo: str, basis: list[object] | None,
) -> tuple[dict[str, object], Rendered]:
    op = event.op
    rendered = human_body(event, record, scope, repo, basis)
    body = rendered.human
    if PROTOCOL_MARKER.search(body):
        die("draft supplies a protocol marker")
    intent = {
        "scope": list(scope), "operation": op, "event": event.event,
        "op_id": operation_id(scope, op, event.event),
    }
    intent["payload_sha"] = payload_id(intent, event.title, body, event.reason)
    expected = {"author": scope.login}
    if op in {"open", "comment"}:
        expected["body"] = body + suffix(marker(intent))
        if op == "open":
            expected.update(title=event.title, state="open")
    else:
        expected.update(
            title=remote.title, state=remote.state, state_reason=remote.state_reason,
        )
        if op == "close":
            expected.update(body=remote.body, state="closed", state_reason=event.reason)
        else:
            expected["body"] = body + suffix(creation_line(record), marker(intent))
    intent["expected"] = expected
    return intent, rendered


def write_request(
    intent: dict[str, object],
) -> tuple[str, str, dict[str, str]]:
    scope = Scope(*intent["scope"])
    path = issue_path(scope.repo, scope.issue)
    op, expected = intent["operation"], intent["expected"]
    if op == "open":
        return "POST", path, {"title": expected["title"], "body": expected["body"]}
    if op == "comment":
        return "POST", f"{path}/comments", {"body": expected["body"]}
    if op == "close":
        return "PATCH", path, {
            "state": "closed", "state_reason": expected["state_reason"],
        }
    return "PATCH", path, {"body": expected["body"]}


@contextmanager
def pending_write(
    ctx: Context, record: dict[str, object], final_checks: Callable[[], None],
) -> Iterator[str]:
    """Persist pending, then run the last checks with exact rollback prepared."""
    task = record["task"]
    name = f"{task}.json"
    try:
        prior = ctx.store.read_bytes("tasks", name)
    except OSError:
        die("local state is not usable")
    if prior is not None and len(prior) > WRITE_CAP:
        die("local record is too large")

    pending, result = temp_name(name), temp_name(name)
    rollback = temp_name(name) if prior is not None else None
    live_names = (result, rollback) if rollback is not None else (result,)
    if len(set((pending, *live_names))) != len(live_names) + 1:
        die("local state is not usable")
    paths = ctx.paths + task_paths(task) + tuple(
        state_path("tasks", n) for n in live_names
    )
    require_private(*paths, state_path("tasks", pending))

    store = ctx.store
    staged = (
        store.stage("tasks", name, rollback, prior)
        if rollback is not None else nullcontext()
    )
    with staged:
        save(store, record, temporary=pending)
        try:
            final_checks()
            require_private(*paths)
        except (OSError, Refused):
            # Restore before dispatch, without repeating the failed gate.
            try:
                if rollback is None:
                    directory = store.dirs["tasks"]
                    os.unlink(name, dir_fd=directory)
                    os.fsync(directory)
                else:
                    store.replace("tasks", rollback, name)
            except OSError:
                die("cannot restore local task state")
            raise
        yield result


def dispatch(
    ctx: Context, record: dict[str, object],
    intent: dict[str, object], rendered: Rendered, raws: tuple[str | None, ...],
) -> dict[str, object]:
    record = {**record, "pending": intent, "basis": rendered.basis}
    # Reserve room for newly issued IDs before any side effect.
    reserve = 10**39
    scope = Scope(*intent["scope"])
    sample = Proof(scope.issue or reserve, scope.issue_id or reserve, reserve)
    state_bytes(finish(record, sample, grant=True))
    state_bytes(finish(record, None, grant=False))
    method, path, payload = write_request(intent)
    evidence = rendered.evidence(str(ctx.approval["repo"]))

    def check_final(denylist: str) -> None:
        check_raw(raws, denylist)
        for field in ("title", "body"):
            if field in payload:
                check_post(
                    payload[field], denylist,
                    evidence if field == "body" else None,
                )

    terms = gate(ctx)
    check_final(terms)
    wire = encode(payload)
    # The task lock stays held across persistence, dispatch and reconciliation.
    # It cannot prevent a human from editing the issue between the last read and write.
    def final_checks() -> None:
        final_terms = gate(ctx)
        if final_terms != terms:
            check_final(final_terms)

    with pending_write(ctx, record, final_checks) as temporary:
        try:
            response = api(path, method=method, payload=wire)
            proof = exact_result(parse_json(response), intent)
        except Rejected:
            return reconcile(ctx, record, temporary=temporary)
        return save_result(ctx, record, proof, temporary=temporary)


def print_receipt(ctx: Context, receipt: dict[str, object], *, repeat: bool) -> None:
    scope = Scope(*receipt["scope"])
    op = receipt["operation"]
    repo = ctx.approval["repo"]
    if op == "open":
        print(f"https://github.com/{repo}/issues/{receipt['issue']}")
    elif op == "comment" and (repeat or scope.mode == "managed"):
        prefix = "already posted: " if repeat else ""
        url = (
            f"https://github.com/{repo}/issues/{scope.issue}"
            f"#issuecomment-{receipt['comment_id']}"
        )
        print(f"{prefix}{url}")


def run_event(  # noqa: PLR0915 - one flow for every operation.
    ctx: Context, task: str, target: int | None, event: Event,
) -> None:
    repo = str(ctx.approval["repo"])
    op = event.op
    edit = op in {"update", "tick"}

    def loaded() -> None:
        nonlocal event
        if event.load is not None:
            draft, raws = event.load()
            event = event._replace(draft=draft, raws=raws, load=None)

    def stored_input(record: dict[str, object], intent: dict[str, object]) -> None:
        # Same event, changed input: refuse before any reconciliation.
        if legacy_basis(op, intent["basis"]) or (
            payload_id(
                intent, event.title,
                human_body(event, record, Scope(*intent["scope"]), repo,
                           intent["basis"], retry=True).human,
                event.reason,
            ) != intent["payload_sha"]
        ):
            die(DIFFERENT)

    def early(record: dict[str, object] | None) -> None:
        # Local refusals only: no remote read and no draft or agent file read.
        if record is None:
            return
        pending = record["pending"]
        if pending is not None:
            scope = Scope(*record["scope"])
            same = pending["op_id"] == operation_id(scope, op, event.event)
            if same and op != "tick":
                loaded()
                stored_input(record, {**pending, "basis": record["basis"]})
            return
        if op == "open":
            if not active(ctx, record) or Scope(*record["scope"]).mode != "managed":
                die("this task already has a record; open refused")
            # The validated binding identifies the exact confirmed creation receipt.
            stored_input(record, record["receipts"][record["binding_id"]])
            return
        if not active(ctx, record):
            return
        scope = Scope(*record["scope"])
        if scope.issue != target or op not in ALLOWED.get(scope.mode, ()):
            return
        if edit:
            edit_parts(record)
        found = record["receipts"].get(operation_id(scope, op, event.event))
        if found is not None and found["status"] == "confirmed" and legacy_basis(
            op, found["basis"],
        ):
            die(DIFFERENT)

    record, reconciled = prepare(ctx, task, early)
    if op == "open":
        if record is not None:
            # Prove the live target directly, even after creation reconciliation.
            fetch_issue(record, Scope(*record["scope"]), require_open=True)
            print_receipt(ctx, record["receipts"][record["binding_id"]], repeat=True)
            return
        scope = new_scope(ctx, task)
        record = new_task(scope.checkout, task, scope)
    else:
        scope = bound(ctx, record, target, op)
    loaded()
    ident = operation_id(scope, op, event.event)
    receipt = record["receipts"].get(ident)
    if receipt is not None:
        if receipt["status"] != "confirmed":
            die("this event was abandoned; it will not be retried")
        if op != "tick":
            stored_input(record, receipt)
        same = reconciled is not None and ident == reconciled["op_id"]
        if not same or (edit and reconciled["expected"]["state"] != "open"):
            fetch_issue(record, scope, require_open=edit)
        print_receipt(ctx, receipt, repeat=True)
        return
    if op == "tick":
        check_raw(event.raws, read_denylist(ctx.root))
    basis = edit_basis(record) if op == "update" else None
    remote = None if op == "open" else fetch_issue(record, scope, require_open=edit)
    if (edit or op == "close") and remote.body != record["body"]:
        die("the issue body changed since the last confirmed write; leaving it alone")
    intent, rendered = make_intent(record, scope, event, remote, repo, basis)
    result = dispatch(ctx, record, intent, rendered, event.raws)
    print_receipt(ctx, result["receipts"][ident], repeat=False)


def open_issue(root: int, task: str, actor: str, event: str) -> None:
    slug("task", task)
    slug("actor", actor)
    slug("event", event)
    denylist = read_denylist(root)
    raw_persona = attribution(root, actor, None)
    title_raw = read_draft(root, task, "title file", "title.txt")
    draft_raw = read_draft(root, task, "body file", f"{event}.md")
    raws = (title_raw, draft_raw, *raw_persona, event)
    check_raw(raws, denylist)
    persona = raw_persona.validated()
    title = normalize_draft(title_raw, "title file")
    draft = normalize_draft(draft_raw, "body file")
    # Content checks need only the origin name and run before any authority check.
    preview(persona, "create", "left", draft, title, denylist)
    drafts = draft_path(task, "title.txt"), draft_path(task, f"{event}.md")
    with mutation(root, task, *drafts) as ctx:
        run_event(ctx, task, None, Event(
            "open", "create", title=title, draft=draft, persona=persona, raws=raws,
        ))


def comment(
    root: int, issue: str, task: str, actor: str, event: str, *via: str,
) -> None:
    number(issue)
    slug("task", task)
    slug("actor", actor)
    slug("event", event)
    if via and len(via) != 2:  # noqa: PLR2004 - "--via" and a poster name.
        usage()
    if via:
        flag, poster = via
        if flag != "--via":
            usage()
        slug("actor", poster)
    denylist = read_denylist(root)
    raw_persona = attribution(root, actor, via[1] if via else None)
    draft_raw = read_draft(root, task, "body file", f"{event}.md")
    raws = (draft_raw, *raw_persona, event)
    check_raw(raws, denylist)
    persona = raw_persona.validated()
    draft = normalize_draft(draft_raw, "body file")
    preview(persona, event, placement(event)[0], draft, "", denylist)
    with mutation(root, task, draft_path(task, f"{event}.md")) as ctx:
        run_event(ctx, task, int(issue), Event(
            "comment", event, draft=draft, persona=persona, raws=raws,
        ))


def update(root: int, issue: str, task: str, event: str) -> None:
    number(issue)
    slug("task", task)
    slug("event", event)

    def load() -> tuple[str, tuple[str, ...]]:
        denylist = read_denylist(root)
        raw = read_draft(root, task, "body file", f"{event}.md")
        raws = (raw, event)
        check_raw(raws, denylist)
        return normalize_draft(raw, "body file"), raws

    with mutation(root, task, draft_path(task, f"{event}.md")) as ctx:
        run_event(ctx, task, int(issue), Event("update", event, load=load))


def tick(root: int, issue: str, *steps: str) -> None:
    number(issue)
    for step in steps:
        slug("step", step)
    read_denylist(root)
    with operation(root) as ctx:
        task = managed_task(ctx, int(issue))
        require_private(*task_paths(task))
        with ctx.store.lock(task_lock(task), exclusive=True):
            for step in steps:
                run_event(ctx, task, int(issue), Event("tick", step, raws=(step,)))


def close(root: int, issue: str, reason: str) -> None:
    number(issue)
    if reason not in {"completed", "not-planned"}:
        usage()
    read_denylist(root)
    with operation(root) as ctx:
        task = managed_task(ctx, int(issue))
        require_private(*task_paths(task))
        with ctx.store.lock(task_lock(task), exclusive=True):
            event = Event("close", "close", reason=reason.replace("-", "_"))
            run_event(ctx, task, int(issue), event)


def closes_line(root: int, task: str) -> None:
    slug("task", task)
    try:
        with mutation(root, task) as ctx:
            record, _ = prepare(ctx, task)
            scope = bound(ctx, record, None, "closes-line")
            fetch_issue(record, scope)
            line = f"Closes #{scope.issue}"
    except Refused as error:
        raise Refused(error.message, REFUSED_CLOSES) from None
    print(line)


def main(argv: list[str]) -> None:
    if not argv:
        usage()
    command, *args = argv
    # Each entry pairs the command with its allowed arities; None has no upper bound.
    commands = {
        "approve": (approve, (0,)),
        "enroll": (enroll, (2,)),
        "revoke": (revoke, (0, 1)),
        "resolve": (resolve, (2,)),
        "open": (open_issue, (3,)),
        "update": (update, (3,)),
        "comment": (comment, (4, 6)),
        "tick": (tick, None),
        "close": (close, (2,)),
        "closes-line": (closes_line, (1,)),
    }
    if command == "check":
        if args:
            usage()
        require_root()
        check()
        return
    if command not in commands:
        usage()
    action, counts = commands[command]
    valid_count = len(args) in counts if counts else len(args) >= MIN_TICK_ARGS
    if not valid_count:
        usage()
    require_root()
    root = os.open(".", DIRECTORY_FLAGS)
    try:
        action(root, *args)
    finally:
        os.close(root)


if __name__ == "__main__":
    try:
        try:
            main(sys.argv[1:])
        except OSError as error:
            # Filesystem and command-launch errors should not produce a traceback.
            die(error.strerror or "I/O error")
    except Refused as error:
        sys.stderr.buffer.write(os.fsencode(f"issue.sh: {error.message}\n"))
        raise SystemExit(error.code) from None
