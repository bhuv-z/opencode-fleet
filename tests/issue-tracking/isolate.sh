#!/bin/bash
set -euo pipefail
umask 077

die() { printf 'isolate: %s\n' "$*" >&2; exit 2; }

inside() {
    local host_net=$1 host_user=$2 host_mnt=$3 seed=$4 uv=$5 uvx=$6 interpreter=$7
    shift 7
    [[ $(readlink /proc/self/ns/net) != "$host_net" &&
       $(readlink /proc/self/ns/user) != "$host_user" &&
       $(readlink /proc/self/ns/mnt) != "$host_mnt" && $(id -u) = 0 ]] ||
        die "user, mount and network isolation not established"
    local routes4 routes6 links cache probe
    routes4=$(ip -4 route show) && routes6=$(ip -6 route show) &&
        links=$(ip -o link show) || die "cannot inspect network namespace"
    [[ -z $routes4 && -z $routes6 && $links == '1: lo:'* && $links != *$'\n'* ]] ||
        die "unexpected routes or interfaces"
    printf 'Isolation: mapped root, no IPv4/IPv6 routes, loopback only\n'
    /usr/bin/python3 -I -S - <<'PY' || die "network negative control failed"
import socket

try:
    with socket.create_connection(("1.1.1.1", 443), timeout=5):
        raise SystemExit("TCP unexpectedly succeeded")
except OSError as error:
    print(f"TCP failed: {error}")
try:
    socket.getaddrinfo("github.com", 443)
except socket.gaierror as error:
    print(f"DNS failed: {error}")
else:
    raise SystemExit("DNS unexpectedly succeeded")
PY

    local dns_status=0
    command -v getent >/dev/null || die "missing DNS negative control: getent"
    getent hosts github.com || dns_status=$?
    [[ $dns_status = 2 ]] || die "getent DNS negative control gave exit $dns_status"
    printf 'getent DNS failed: exit %s\n' "$dns_status"

    mkdir -p "$HOME" "$TMPDIR" "$UV_CACHE_DIR" "$ISSUE_TEST_ROOT"/{bin,tmpfs} \
        "$XDG_CONFIG_HOME" "$XDG_CACHE_HOME" "$XDG_DATA_HOME" "$XDG_STATE_HOME" \
        "$XDG_RUNTIME_DIR"
    mount -t tmpfs -o size=64m tmpfs "$ISSUE_TEST_ROOT/tmpfs" ||
        die "cannot mount tmpfs"
    [[ $(stat -f -c %T "$ISSUE_TEST_ROOT/tmpfs") = tmpfs ]] &&
        touch "$ISSUE_TEST_ROOT/tmpfs/probe" || die "tmpfs probe failed"
    # The mount stays for the namespace lifetime; case workspaces live on it.
    printf 'tmpfs: mount and write succeeded; kept for namespace lifetime\n'

    cp -a "$seed"/. "$UV_CACHE_DIR"/ || die "cannot copy approved cache"
    cache=$("$uv" cache dir) || die "uv cache dir failed"
    printf 'uv cache dir: %s\n' "$cache"
    [[ $cache == "$UV_CACHE_DIR" ]] || die "uv cache dir differs from UV_CACHE_DIR"
    for dir in "$UV_CACHE_DIR" "$TMPDIR"; do
        probe=$(mktemp "$dir/.write-probe.XXXXXXXX") &&
            printf 'probe\n' > "$probe" && rm -- "$probe" ||
            die "scratch write probe failed"
    done
    printf 'Cache dir matches; scratch cache and TMPDIR write probes passed\n'

    local tool program scratch_bin="$ISSUE_TEST_ROOT/bin"
    for tool in bash env git python3 dirname basename cat chmod cmp cp cut date find \
        grep head hostname id ln mkdir mkfifo mktemp mount mv readlink realpath rm \
        sed sha256sum sort stat tail tar test touch tr umount wc; do
        program=$(command -v "$tool") || die "missing tool: $tool"
        # test is also a Bash builtin.
        [[ $program = /* ]] || program="/usr/bin/$tool"
        [[ -x $program ]] || die "missing executable: $program"
        ln -s -- "$program" "$scratch_bin/$tool"
    done
    printf '#!/bin/bash\nexec /usr/bin/python3 -I -S %q "$@"\n' \
        "${BASH_SOURCE[0]%/*}/fake_gh.py" > "$scratch_bin/gh"
    cat > "$scratch_bin/uvx" <<'SH'
#!/bin/bash
case "${1:-}:${2:-}" in
    --offline:ruff|--offline:bandit) ;;
    *) echo 'uvx: only --offline ruff or --offline bandit is allowed' >&2; exit 2 ;;
esac
SH
    printf 'UV_PYTHON=%q exec %q "$@"\n' "$interpreter" "$uvx" >> "$scratch_bin/uvx"
    chmod +x "$scratch_bin"/{gh,uvx}
    printf '{}\n' > "$FAKE_GH_STATE"
    export PATH="$scratch_bin"
    export ISSUE_TEST_NET_NS
    ISSUE_TEST_NET_NS=$(readlink /proc/self/ns/net)
    [[ $(command -v gh) = "$scratch_bin/gh" &&
       ! ${GH_CONFIG_DIR+x} && ! ${GH_TOKEN+x} && ! ${GITHUB_TOKEN+x} ]] ||
        die "fake gh or isolated environment unavailable"
    printf 'Fake gh: %s\n' "$(command -v gh)"
    git config --global --list || die "cannot inspect isolated git config"
    python3 --version && git --version || die "cannot run system tools"
    printf 'uvx Python: %s (Ruff/Bandit only)\n' "$interpreter"
    uvx --offline ruff --version && uvx --offline bandit --version ||
        die "approved offline tools unavailable"
    touch "$ISSUE_TEST_ROOT/preflight-passed"
    "$@"
}

if [[ ${1:-} = --inside ]]; then
    shift
    inside "$@"
    exit
fi

[[ $# -ge 3 && $2 = -- ]] ||
    die "usage: bash tests/issue-tracking/isolate.sh NEW_SCRATCH_DIR -- COMMAND [ARG ...]"

host_home=${HOME:?}
export PATH=/usr/bin:/bin:/usr/sbin:/sbin LC_ALL=C
script=$(realpath -- "${BASH_SOURCE[0]}")
clone=$(realpath -- "${script%/*}/../..")
[[ $PWD = "$clone" ]] || die "launch from the checkout root"
run_area=$(realpath -e -- "$clone/../run") || die "missing staging run directory"
[[ $run_area = "$clone/../run" || $run_area = "${clone%/*}/run" ]] ||
    die "staging run directory cannot be a symlink"
parent=$(realpath -e -- "$(dirname -- "$1")") || die "scratch parent does not exist"
leaf=$(basename -- "$1")
[[ $parent = "$run_area" || $parent = "$run_area/"* ]] ||
    die "scratch must be under ../run"
[[ $leaf =~ ^[a-zA-Z0-9][a-zA-Z0-9._-]*$ ]] || die "invalid scratch name"
scratch="$parent/$leaf"
shift 2

seed="$run_area/R0/cache/uv"
original="$host_home/.cache/uv"
uv="$host_home/.local/bin/uv"
uvx="$host_home/.local/bin/uvx"
interpreter="$host_home/.local/share/uv/python/cpython-3.13.12-linux-x86_64-gnu/bin/python3"
[[ -d $seed && -d $original && -x $uv && -x $uvx && -x $interpreter ]] ||
    die "approved R0 cache, original listing or pinned tools unavailable"
mkdir -- "$scratch" || die "scratch must be new"

listing_hash() {
    find "$original" -printf '%P\t%y\t%m\t%u\t%g\t%s\t%T@\n' | sort | sha256sum
}

launch() {
    local before after result host_net host_user host_mnt
    before=$(listing_hash) || die "cannot hash original cache listing"
    printf 'Original cache listing before: %s\n' "$before"
    host_net=$(readlink /proc/self/ns/net) &&
        host_user=$(readlink /proc/self/ns/user) &&
        host_mnt=$(readlink /proc/self/ns/mnt) || die "cannot identify host namespaces"
    result=0
    /usr/bin/env -i \
        PATH="$PATH" LC_ALL=C HOME="$scratch/home" \
        XDG_CONFIG_HOME="$scratch/home/config" XDG_CACHE_HOME="$scratch/home/cache" \
        XDG_DATA_HOME="$scratch/home/data" XDG_STATE_HOME="$scratch/home/state" \
        XDG_RUNTIME_DIR="$scratch/home/runtime" XDG_CONFIG_DIRS="$scratch/home/config" \
        XDG_DATA_DIRS="$scratch/home/data" TMPDIR="$scratch/tmp" \
        GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 GIT_TERMINAL_PROMPT=0 \
        UV_CACHE_DIR="$scratch/cache/uv" RUFF_CACHE_DIR="$scratch/cache/ruff" \
        UV_OFFLINE=1 UV_PYTHON_DOWNLOADS=never \
        FAKE_GH_STATE="$scratch/fake-gh.json" ISSUE_TEST_ROOT="$scratch" \
        /usr/bin/unshare --user --map-root-user --mount --net -- \
        /bin/bash "$script" --inside "$host_net" "$host_user" "$host_mnt" \
        "$seed" "$uv" "$uvx" "$interpreter" "$@" || result=$?
    after=$(listing_hash) || die "cannot rehash original cache listing"
    printf 'Original cache listing after:  %s\n' "$after"
    [[ $before = "$after" ]] || die "original cache listing changed"
    [[ -f $scratch/preflight-passed ]] || die "preflight did not complete; command not run"
    printf 'Original cache listing unchanged; namespace command exit: %s\n' "$result"
    return "$result"
}

set +e
(set -e; launch "$@") 2>&1 | /usr/bin/tee "$scratch/isolate.log"
results=("${PIPESTATUS[@]}")
[[ ${results[1]} = 0 ]] || die "cannot write isolation log"
exit "${results[0]}"
