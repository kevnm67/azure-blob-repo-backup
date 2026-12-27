#!/usr/bin/env bash
# check_release_notes.sh — release notes must be written for people, not copied from commits.
# Same rules as engineering-toolkit's scripts/ci/release_notes.sh, for a single-package repo.
#
# A note is release-notes/<slug>.md, added by the PR that changes behaviour. release-notes/README.md says how to write one.
#
# Usage:
#   check_release_notes.sh all                        every note in release-notes/ is human-written (exit 1 otherwise)
#   check_release_notes.sh pr "<title>" [<base-ref>]  a feat/fix/perf (or "!") PR adds at least one human-written note
#                                                      (PR_TITLE, BASE_REF and PR_BODY may come from the environment; base defaults to origin/main)
set -euo pipefail

NOTES_DIR=release-notes
NOTES_MIN_WORDS=4
RELEASING_RE='^([a-zA-Z]+(\([^)]*\))?!|(feat|fix|perf)(\([^)]*\))?):'

# is_human — reads one note on stdin. Fails on an "#"/"##" heading (it would cut a changelog section) and when
# what is left after dropping headings, comments, commit subjects and hashes is not a sentence.
is_human() {
  local line words=0 comment=0
  local -a w
  local type_re='^(feat|fix|docs|style|refactor|perf|test|chore|ci|build|revert)(\([^)]*\))?!?:'
  local hash_re=$'(^[0-9a-f]{7,40}([[:space:]]|$))|(\\(`?[0-9a-f]{7,40}`?\\)$)'
  while IFS= read -r line || [[ -n ${line} ]]; do
    line=${line%$'\r'}
    if ((comment)); then
      [[ ${line} == *'-->'* ]] || continue
      line=${line#*-->}
      comment=0
    fi
    while [[ ${line} == *'<!--'*'-->'* ]]; do line="${line%%<!--*}${line#*-->}"; done
    if [[ ${line} == *'<!--'* ]]; then
      line=${line%%<!--*}
      comment=1
    fi
    [[ ${line} =~ ^##?[[:space:]] ]] && return 1
    [[ ${line} =~ ^[[:space:]]*# ]] && continue
    [[ ${line} =~ ^[[:space:]]*([-*+]|[0-9]+\.)[[:space:]]+(.*)$ ]] && line=${BASH_REMATCH[2]}
    [[ ${line} =~ ${type_re} || ${line} =~ ${hash_re} || ${line} == "Merge pull request"* || ${line} == "Merge branch"* ]] && continue
    read -r -a w <<<"${line}"
    words=$((words + ${#w[@]}))
  done
  ((words >= NOTES_MIN_WORDS))
}

check_file() {
  if is_human <"$1"; then return 0; fi
  echo "check_release_notes: $1 is not a human-written note (commit lists, hashes and '#'/'##' headings do not count)" >&2
  return 1
}

check_all() {
  local file failed=0
  [[ -f ${NOTES_DIR}/README.md ]] || { echo "check_release_notes: ${NOTES_DIR}/README.md is missing" >&2; return 1; }
  for file in "${NOTES_DIR}"/*.md; do
    [[ -f ${file} && ${file} != "${NOTES_DIR}/README.md" ]] || continue
    check_file "${file}" || failed=1
  done
  return "${failed}"
}

check_pr() {
  local title=${1:-${PR_TITLE:-}} base=${2:-${BASE_REF:-origin/main}} file found=0 failed=0
  [[ -n ${title} ]] || { echo "check_release_notes: no title given (arg or PR_TITLE)" >&2; return 1; }
  [[ ${title} =~ ^chore\(release\): ]] && return 0
  if ! [[ ${title} =~ ${RELEASING_RE} ]] && ! grep -Eq '^BREAKING[ -]CHANGE:' <<<"${PR_BODY:-}"; then
    return 0
  fi
  while IFS= read -r file; do
    [[ ${file} == *.md && ${file} != "${NOTES_DIR}/README.md" && -f ${file} ]] || continue
    found=1
    check_file "${file}" || failed=1
  done < <(git diff --no-renames --diff-filter=A --name-only "${base}...HEAD" -- "${NOTES_DIR}")
  if ((!found)); then
    echo "check_release_notes: '${title}' changes behaviour but adds no release note: write ${NOTES_DIR}/<slug>.md (see ${NOTES_DIR}/README.md)" >&2
    return 1
  fi
  return "${failed}"
}

case "${1:-}" in
  all) check_all ;;
  pr) shift; check_pr "$@" ;;
  *) echo "Usage: $0 all | pr \"<title>\" [<base-ref>]" >&2; exit 2 ;;
esac
