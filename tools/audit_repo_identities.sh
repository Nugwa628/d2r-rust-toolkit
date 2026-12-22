#!/usr/bin/env bash
# audit_repo_identities.sh — Audit git repo(s) for safe public-commit identities and backup-ref push traps.
#
# Checks each repository for:
#   1. Repo-local `user.name` and `user.email` explicitly configured (prevents silent global personal email leaks).
#   2. Non-noreply personal emails in repo-local config or in commit author/committer history
#      over `upstream/main..HEAD` (or `--range <revspec>`).
#   3. Presence of local `refs/backup/*` refs, emitting a loud warning against `git push --all` / `--mirror`.
#
# Usage:
#   ./tools/audit_repo_identities.sh [--range REV_RANGE] [--allow-email REGEX] [REPO_DIR ...]

set -euo pipefail

RANGE=""
ALLOW_EMAIL_REGEX='(@users\.noreply\.github\.com$|@example\.(com|org|net|invalid)$)'
REPOS=()

usage() {
  sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --range)
      RANGE="$2"
      shift 2
      ;;
    --allow-email)
      ALLOW_EMAIL_REGEX="$2"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    -*)
      echo "error: unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
    *)
      REPOS+=("$1")
      shift
      ;;
  esac
done

if [ "${#REPOS[@]}" -eq 0 ]; then
  REPOS=(".")
fi

FAILURES=0

is_allowed_email() {
  local email="$1"
  printf '%s\n' "$email" | grep -Eiq "$ALLOW_EMAIL_REGEX"
}

audit_one() {
  local repo="$1"
  if ! git -C "$repo" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    echo "ERROR [$repo]: not a git repository" >&2
    FAILURES=$((FAILURES + 1))
    return
  fi

  local repo_fail=0
  local local_name=""
  local local_email=""
  local_name=$(git -C "$repo" config --local --get user.name 2>/dev/null || true)
  local_email=$(git -C "$repo" config --local --get user.email 2>/dev/null || true)

  echo "=== Auditing git identities: $repo ==="
  if [ -z "$local_name" ]; then
    echo "  FAIL: repo-local user.name is unset (set with: git -C \"$repo\" config --local user.name \"<handle>\")"
    repo_fail=1
  else
    echo "  OK:   repo-local user.name = $local_name"
  fi

  if [ -z "$local_email" ]; then
    echo "  FAIL: repo-local user.email is unset (risk of inheriting global personal email!)"
    repo_fail=1
  elif ! is_allowed_email "$local_email"; then
    echo "  FAIL: repo-local user.email '$local_email' is not a noreply/allowed address"
    repo_fail=1
  else
    echo "  OK:   repo-local user.email = $local_email"
  fi

  # Determine commit scan range (default: upstream/main..HEAD when upstream/main exists, else HEAD).
  local scan_range="$RANGE"
  if [ -z "$scan_range" ]; then
    if git -C "$repo" rev-parse --verify --quiet refs/remotes/upstream/main >/dev/null 2>&1; then
      scan_range="upstream/main..HEAD"
    elif git -C "$repo" rev-parse --verify --quiet HEAD >/dev/null 2>&1; then
      scan_range="HEAD"
    else
      scan_range=""
    fi
  fi

  if [ -n "$scan_range" ]; then
    local bad_commits=0
    while IFS=$'\t' read -r sha aemail cemail; do
      [ -z "$sha" ] && continue
      if ! is_allowed_email "$aemail"; then
        echo "  FAIL: commit ${sha:0:12} has non-noreply author email: $aemail"
        bad_commits=$((bad_commits + 1))
      fi
      if ! is_allowed_email "$cemail"; then
        echo "  FAIL: commit ${sha:0:12} has non-noreply committer email: $cemail"
        bad_commits=$((bad_commits + 1))
      fi
    done < <(git -C "$repo" log --format='%H%x09%ae%x09%ce' "$scan_range")

    if [ "$bad_commits" -gt 0 ]; then
      repo_fail=1
    else
      echo "  OK:   commit emails clean across range '$scan_range'"
    fi
  else
    echo "  NOTE: repository has no commits yet; skipped history scan"
  fi

  local backup_refs=""
  backup_refs=$(git -C "$repo" for-each-ref --format='%(refname)' refs/backup/ 2>/dev/null || true)
  if [ -n "$backup_refs" ]; then
    local backup_count
    backup_count=$(printf '%s\n' "$backup_refs" | wc -l | tr -d ' ')
    echo "  WARN: $backup_count local refs/backup/* ref(s) present!"
    echo "        DO NOT run 'git push --all' or 'git push --mirror' (backup refs may hold pre-rewrite personal emails)."
    echo "        Always push explicit refspecs only (e.g. git push origin <branch>:refs/heads/<branch>)."
  fi

  if [ "$repo_fail" -ne 0 ]; then
    FAILURES=$((FAILURES + 1))
  fi
}

for r in "${REPOS[@]}"; do
  audit_one "$r"
done

if [ "$FAILURES" -gt 0 ]; then
  echo "audit_repo_identities: FAILED ($FAILURES repo(s) have identity issues)" >&2
  exit 1
fi

echo "audit_repo_identities: OK (${#REPOS[@]} repo(s) clean)"
exit 0
