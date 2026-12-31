#!/usr/bin/env bash
# Mirror fleet progress to a GitHub issue, labelling each post with its actor.
# Run from the project root. See ../SKILL.md for when to use each command.
set -euo pipefail
export GH_PROMPT_DISABLED=1

usage() {
	cat >&2 <<'USAGE'
usage: issue.sh check
       issue.sh open    <task> <actor> <title> <body-file>
       issue.sh update  <issue> <task> <body-file>
       issue.sh comment <issue> <task> <actor> <event> <body-file> [--via <poster>]
       issue.sh tick    <issue> <step-id>...
       issue.sh close   <issue> completed|not-planned
USAGE
	exit 2
}
die() { printf 'issue.sh: %s\n' "$1" >&2; exit 1; }
slug() { [[ "$2" =~ ^[A-Za-z0-9][A-Za-z0-9_-]*$ ]] || die "$1 must be letters, digits, - or _: $2"; }
number() { [[ "$1" =~ ^[0-9]+$ ]] || die "issue must be a number: $1"; }

# Always name the repo from origin: in a fork, gh can default to the parent.
find_repo() {
	command -v gh >/dev/null || die "gh is not installed"
	local url
	url="$(git remote get-url origin 2>/dev/null)" || die "no origin remote"
	if [[ "$url" =~ ^(https://([^/@]+@)?github\.com/|git@github\.com:|ssh://git@github\.com/)([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)$ ]]; then
		repo="${BASH_REMATCH[3]}/${BASH_REMATCH[4]%.git}"
	else
		die "origin is not a github.com repository"
	fi
}

# The model comes from the agent's own file, never from what an agent claims.
label() {
	slug actor "$1"
	local file=".opencode/agents/$1.md" model
	[ -f "$file" ] || die "unknown actor: $1 (no $file)"
	model="$(sed -n 's/^model:[[:space:]]*//p' "$file" | head -n 1 | tr -d '\r')"
	printf '**%s** (`%s`)' "$1" "${model:-model not set}"
}

# Privacy gate. Every write goes through here and there is no override.
# It reports the rule and line number, never the matched text.
blocked=0
rule() { # rule <reason> <text> <grep-option> <pattern>
	local hits status=0 lines
	hits="$(LC_ALL=C grep -an "$3" -e "$4" <<< "$2" 2>/dev/null)" || status=$?
	# 0 is a match and 1 is none. Anything else means the rule did not run.
	[ "$status" -le 1 ] || die "a privacy rule failed to run ($1); nothing was posted"
	if [ "$status" -eq 0 ]; then
		lines="$(cut -d: -f1 <<< "$hits" | head -n 5 | tr '\n' ' ')"
		printf 'issue.sh: BLOCKED: %s (line %s)\n' "$1" "${lines% }" >&2
		blocked=1
	fi
}

identity() { # values that identify the person or machine running this
	printf '%s\n' "${USER:-}" "${USERNAME:-}" "${LOGNAME:-}" "${HOSTNAME:-}" "${COMPUTERNAME:-}"
	printf '%s\n' "${HOME:-}" "${USERPROFILE:-}" | sed 's#.*[/\\]##'
	id -un 2>/dev/null || true
	hostname 2>/dev/null || true
	git config user.name 2>/dev/null || true
	git config user.email 2>/dev/null || true
}

check_text() {
	local text="$1" paths who term deny=.opencode/issue-denylist.txt
	blocked=0
	[ "${#text}" -le 60000 ] || die "text is too long for GitHub"

	# Not paths: the scheme of a web link, and closing HTML tags.
	paths="$(printf '%s\n' "$text" | sed -E 's#https?://##g; s#</[A-Za-z][A-Za-z0-9]*>##g')"
	local abs='absolute path; use one relative to the project root'
	rule "$abs" "$paths" -E '(^|[^]A-Za-z0-9_.*)}-])/+[A-Za-z0-9_.~$-]'
	rule "$abs" "$paths" -iE '(^|[^A-Za-z0-9.-])/+(home|users|root|tmp|private|etc|var|usr|opt|mnt|media|srv|proc|sys|dev|volumes|workspaces?|[a-z])/'
	rule "$abs" "$paths" -E '(^|[^A-Za-z0-9_])-[A-Za-z]/[A-Za-z]'
	rule "$abs" "$paths" -E '(^|[^A-Za-z0-9])[A-Za-z]:[\\/]'
	rule "$abs" "$paths" -iE '(^|[^A-Za-z0-9_.-])\\+[A-Za-z0-9_.$-]+\\'
	rule 'file link' "$text" -iE 'file:/'
	rule 'home folder path' "$text" -E '~[A-Za-z0-9_-]*[/\\]'
	rule 'home folder variable' "$text" -iE '\$\{?(HOME|USERPROFILE)|\$env:|%(USERPROFILE|HOMEPATH|APPDATA|LOCALAPPDATA|TEMP|TMP|USERNAME)%'
	rule 'path outside the project' "$text" -E '(^|[^.])\.\.[/\\]'
	rule 'encoded slash or character' "$text" -iE '%(2f|5c|3a)|&#|&(sol|bsol);'

	rule 'email address' "$text" -E '[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}'
	rule '@mention; put package names in backticks' "$text" -E '(^|[^A-Za-z0-9`])@[A-Za-z0-9]'
	rule 'phone number' "$text" -E '\+[0-9][0-9 ().-]{7,}[0-9]|(^|[^0-9])\(?[0-9]{3}\)?[-. ][0-9]{3}[-. ][0-9]{4}([^0-9]|$)'
	rule 'ID or card number' "$text" -E '(^|[^0-9-])[0-9]{3}-[0-9]{2}-[0-9]{4}([^0-9-]|$)|(^|[^0-9A-Fa-f])([0-9][ -]?){12,18}[0-9]([^0-9A-Fa-f]|$)'
	rule 'IP address' "$(printf '%s\n' "$text" | sed -E 's/(^|[^0-9.])(127\.0\.0\.1|0\.0\.0\.0)/\1/g')" -E '(^|[^0-9.])([0-9]{1,3}\.){3}[0-9]{1,3}([^0-9.]|$)'
	rule 'IP or hardware address' "$text" -iE '([0-9a-f]{1,4}:){4,}[0-9a-f]{0,4}|[0-9a-f]{0,4}::[0-9a-f]{1,4}:[0-9a-f]'

	rule 'credential' "$text" -E 'gh[pousr]_[A-Za-z0-9]{16}|github_pat_|sk-[A-Za-z0-9_-]{16}|AKIA[0-9A-Z]{12}|AIza[0-9A-Za-z_-]{20}|xox[abeprs]-|eyJ[A-Za-z0-9_-]{8,}\.eyJ|PRIVATE KEY|://[^/ ]+:[^/ @]+@'
	rule 'credential' "$text" -iE '(password|passwd|secret|token|api[_-]?key)["'"'"']?[[:space:]]*[=:][[:space:]]*["'"'"']?[A-Za-z0-9+/_.-]{8,}'

	# Links to this repository may hold the owner's account name.
	who="${text//github.com\/$repo/}"
	who="${who,,}" # some grep builds crash on -i with -F
	while IFS= read -r term; do
		term="${term%$'\r'}"
		term="${term,,}"
		[ "${#term}" -ge 3 ] || continue
		case "$term" in root | user | users | admin | administrator | ubuntu | debian | node | runner | localhost) continue ;; esac
		rule 'name of this user or machine' "$who" -wF "$term"
	done < <(identity | sort -u)
	if [ -f "$deny" ]; then
		while IFS= read -r term || [ -n "$term" ]; do
			term="${term%$'\r'}"
			[ -z "$term" ] || rule 'term on the project denylist' "${text,,}" -F "${term,,}"
		done < "$deny"
	fi
	[ "$blocked" -eq 0 ] || die "nothing was posted; rewrite the text and try again"
}

read_body() {
	[ -s "$1" ] || die "body file is missing or empty: $1"
	body="$(tr -d '\r' < "$1")"
}

current_body() { gh issue view "$1" --repo "$repo" --json body --jq .body | tr -d '\r'; }

tick_step() { # returns 1 when the step has no checklist line
	printf '%s\n' "$body" | grep -Eq "^- \[[ x]\] \*\*$1\*\*" || return 1
	body="$(printf '%s\n' "$body" | sed "s/^- \[ \] \*\*$1\*\*/- [x] **$1**/")"
}

[ "$#" -ge 1 ] || usage
cmd="$1"
shift

case "$cmd" in
check)
	[ "$#" -eq 0 ] || usage
	find_repo
	gh auth status --hostname github.com >/dev/null 2>&1 || die "gh is not logged in to github.com"
	gh repo view "$repo" --json nameWithOwner,visibility,hasIssuesEnabled \
		--jq '"repo=\(.nameWithOwner) visibility=\(.visibility) issues_enabled=\(.hasIssuesEnabled)"'
	;;
open)
	[ "$#" -eq 4 ] || usage
	slug task "$1"
	who="$(label "$2")"
	read_body "$4"
	find_repo
	marker="<!-- fleet-issue task=$1 -->"
	text="$(printf 'Opened by %s\n\n%s\n\n%s' "$who" "$body" "$marker")"
	check_text "$3"
	check_text "$text"
	found="$(gh issue list --repo "$repo" --author @me --state all --limit 500 --json url,body \
		--jq "[.[] | select(.body | contains(\"$marker\")) | .url][0] // empty")"
	if [ -n "$found" ]; then
		printf 'already open: %s\n' "$found"
		exit 0
	fi
	printf '%s\n' "$text" | gh issue create --repo "$repo" --title "$3" --body-file -
	;;
update)
	[ "$#" -eq 3 ] || usage
	number "$1"
	slug task "$2"
	read_body "$3"
	new="$body"
	find_repo
	marker="<!-- fleet-issue task=$2 -->"
	old="$(current_body "$1")"
	case "$old" in *"$marker"*) ;; *) die "issue $1 was not opened for task $2; leaving its description alone" ;; esac
	body="$(printf '%s\n\n%s\n\n%s' "${old%%$'\n'*}" "$new" "$marker")"
	# Steps already ticked stay ticked.
	while IFS= read -r step; do
		[ -z "$step" ] || tick_step "$step" || true
	done < <(printf '%s\n' "$old" | sed -nE 's/^- \[x\] \*\*([A-Za-z0-9_-]+)\*\*.*/\1/p')
	check_text "$body"
	printf '%s\n' "$body" | gh issue edit "$1" --repo "$repo" --body-file -
	;;
comment)
	[ "$#" -eq 5 ] || [ "$#" -eq 7 ] || usage
	number "$1"
	slug task "$2"
	slug event "$4"
	who="$(label "$3")"
	if [ "$#" -eq 7 ]; then
		[ "$6" = "--via" ] || usage
		via="$(label "$7")"
		[ "$3" = "$7" ] || who="$who, posted by $via"
	fi
	read_body "$5"
	find_repo
	marker="<!-- fleet-comment task=$2 actor=$3 event=$4 -->"
	text="$(printf '%s · %s\n\n%s\n\n%s' "$who" "$4" "$body" "$marker")"
	check_text "$text"
	found="$(gh issue view "$1" --repo "$repo" --json comments \
		--jq "[.comments[] | select(.viewerDidAuthor and (.body | contains(\"$marker\"))) | .url][0] // empty")"
	if [ -n "$found" ]; then
		printf 'already posted: %s\n' "$found"
		exit 0
	fi
	printf '%s\n' "$text" | gh issue comment "$1" --repo "$repo" --body-file -
	;;
tick)
	[ "$#" -ge 2 ] || usage
	number "$1"
	issue="$1"
	shift
	find_repo
	body="$(current_body "$issue")"
	for step in "$@"; do
		slug step "$step"
		tick_step "$step" || die "no checklist line for step $step"
	done
	check_text "$body"
	printf '%s\n' "$body" | gh issue edit "$issue" --repo "$repo" --body-file -
	;;
close)
	[ "$#" -eq 2 ] || usage
	number "$1"
	case "$2" in
	completed) reason="completed" ;;
	not-planned) reason="not planned" ;;
	*) usage ;;
	esac
	find_repo
	gh issue close "$1" --repo "$repo" --reason "$reason"
	;;
*) usage ;;
esac
