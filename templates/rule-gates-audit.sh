#!/usr/bin/env bash
# rule-gates-audit.sh — Run the three canonical d2-server rule-gate ripgrep queries
# against a d2-server checkout (Track B Phase 2 / GameRules audit).
#
# Usage:
#   ./rule-gates-audit.sh [--tsv] [PATH_TO_D2_SERVER]
#
# Queries audited in d2-server/docs/rule-gates/INDEX.tsv:
#   1. d2r34_rules      — branches checking GameRules / D2R data predicates
#   2. d2r34_skill      — branches checking D2R 3.4 skill or schema predicates
#   3. skill_id_compare — literal skill_id / skill comparisons & match arms

set -euo pipefail

FORMAT="human"
SERVER_DIR="."

while [ "$#" -gt 0 ]; do
  case "$1" in
    --tsv)
      FORMAT="tsv"
      shift
      ;;
    -h|--help)
      sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'
      exit 0
      ;;
    *)
      SERVER_DIR="$1"
      shift
      ;;
  esac
done

if ! command -v rg >/dev/null 2>&1; then
  echo "error: ripgrep (rg) is required on PATH" >&2
  exit 2
fi

TARGET_REL="crates/d2-server-game/src"
if [ ! -d "$SERVER_DIR/$TARGET_REL" ]; then
  echo "error: $SERVER_DIR/$TARGET_REL not found (pass a d2-server checkout path)" >&2
  exit 2
fi

run_query() {
  local name="$1"
  local pattern="$2"
  local matches=""
  local rc=0

  matches=$(cd "$SERVER_DIR" && rg -n --no-heading --color=never "$pattern" "$TARGET_REL") || rc=$?
  if [ "$rc" -gt 1 ]; then
    echo "error: rg failed for query '$name' (exit $rc)" >&2
    exit "$rc"
  fi

  local count=0
  if [ -n "$matches" ]; then
    count=$(printf '%s\n' "$matches" | wc -l | tr -d ' ')
  fi

  if [ "$FORMAT" = "tsv" ]; then
    if [ -n "$matches" ]; then
      printf '%s\n' "$matches" | while IFS= read -r line; do
        local file rest lineno snippet
        file="${line%%:*}"
        rest="${line#*:}"
        lineno="${rest%%:*}"
        snippet="${rest#*:}"
        # Replace tabs in code snippets so TSV columns stay well-formed.
        snippet=$(printf '%s' "$snippet" | tr '\t' ' ')
        printf '%s\t%s\t%s\t%s\tpending\n' "$name" "$file" "$lineno" "$snippet"
      done
    fi
  else
    printf '=== %s (%s matches) ===\n' "$name" "$count"
    if [ -n "$matches" ]; then
      printf '%s\n' "$matches"
    fi
    printf '\n'
  fi
}

if [ "$FORMAT" = "tsv" ]; then
  printf 'query\tfile\tline\tsnippet\tdisposition\n'
fi

run_query "d2r34_rules" \
  'uses_d2r34_rules\(|\.is_d2r34\(\)|GameRules::D2r34\b|uses_d2r_data\('

run_query "d2r34_skill" \
  'uses_d2r34_skill\(|uses_d2r_schema\('

run_query "skill_id_compare" \
  '\b(skill_id|skill)\s*(==|!=)\s*[\w:]+|\.contains\(&(skill_id|skill)\)|matches!\(\s*(self\.)?(skill_id|skill)\b|\b(skill_id|skill)\s*(>=|<=|<|>)\s*\d+'
