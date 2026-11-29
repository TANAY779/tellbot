#!/usr/bin/env bash
# Search the repo for the exact API key values stored in .env.
# Prints FILE NAMES only, never the matching text. Exit 1 on any hit, 0 if clean.
# Checks: tracked files (working tree), staged files (index), untracked files
# that `git add -A` would pick up, and every commit in history.
# Why exact values and not a prefix regex like "AIza..."? Key formats vary by
# provider, and a prefix grep would also flag docs that merely describe keys.
#
# Usage: src/tools/check_secrets.sh [path/to/.env]    (run before every push)
set -uo pipefail

root=$(git -C "$(dirname "$0")" rev-parse --show-toplevel) || exit 2
cd "$root"
env_file=${1:-$root/.env}
[[ -f $env_file ]] || { echo "check_secrets: $env_file not found"; exit 2; }

# KEY=VALUE lines -> VALUE, dropping an optional "export " and surrounding quotes.
# Values shorter than 8 chars are skipped (too likely to match by accident).
values() {
  sed -nE 's/^[[:space:]]*(export[[:space:]]+)?[A-Za-z_][A-Za-z0-9_]*[[:space:]]*=[[:space:]]*//p' "$env_file" \
    | sed -E "s/^\"(.*)\"[[:space:]]*\$/\1/; s/^'(.*)'[[:space:]]*\$/\1/" \
    | awk 'length($0) >= 8'
}
n=$(values | wc -l)
[[ $n -gt 0 ]] || { echo "check_secrets: no values found in $env_file"; exit 2; }

# Values are passed through process substitution, so they never touch disk or argv.
hits=0
report() {  # $1 = label; stdin = file names
  local found; found=$(cat)
  if [[ -n $found ]]; then
    hits=1; echo "LEAK in $1:"; echo "$found" | sed 's/^/  /'
  fi
}
# Note: `cmd | report` would run report in a subshell and lose hits=1,
# so each search feeds report through `< <(cmd)` instead.
git ls-files --error-unmatch -- "$(realpath --relative-to="$root" "$env_file")" >/dev/null 2>&1 \
  && report "tracked .env" < <(echo ".env itself is tracked!")
report "tracked files" < <(git grep -l -I -F -f <(values) -- . 2>/dev/null)
report "staged files" < <(git grep -l -I -F --cached -f <(values) -- . 2>/dev/null)
report "untracked, not ignored files" < <(git ls-files -z --others --exclude-standard \
  | xargs -0 -r grep -l -I -F -f <(values) -- 2>/dev/null)
revs=$(git rev-list --all 2>/dev/null)
[[ -n $revs ]] && report "git history (commit:file)" < <(git grep -l -I -F -f <(values) $revs -- 2>/dev/null)

if [[ $hits -eq 0 ]]; then
  echo "check_secrets: clean ($n key values checked)"
else
  echo "check_secrets: FAILED. Remove the key from those files (and rotate it if it was ever pushed)."
fi
exit $hits
