#!/bin/bash
# PreToolUse guard (Tej, 2026-12-19: "merge when green"). Claude may merge a
# pull request only when every GitHub check on its head commit has passed.
# A merge while any check is failing or still running is refused (exit 2).
cmd=$(jq -r '.tool_input.command // ""')
echo "$cmd" | grep -Eq '(gh pr merge|/pulls/[0-9]+/merge|auto_merge)' || exit 0
repo=$(git remote get-url origin 2>/dev/null | sed -E 's#.*github.com[:/]##; s#\.git$##')
num=$(echo "$cmd" | grep -Eo '/pulls/[0-9]+/' | grep -Eo '[0-9]+' | head -1)
[ -z "$num" ] && num=$(echo "$cmd" | grep -Eo 'gh pr merge +[0-9]+' | grep -Eo '[0-9]+$')
r=$(echo "$cmd" | grep -Eo 'repos/[^/ ]+/[^/ ]+/pulls' | sed -E 's#repos/##; s#/pulls##' | head -1)
[ -n "$r" ] && repo=$r
if [ -z "$num" ]; then echo "Merge refused: name the PR number so its checks can be read." >&2; exit 2; fi
sha=$(gh api "repos/$repo/pulls/$num" -q .head.sha 2>/dev/null) || { echo "Merge refused: could not read PR $num." >&2; exit 2; }
runs=$(gh api "repos/$repo/commits/$sha/check-runs?per_page=100" -q '.check_runs[]|"\(.name) \(.status) \(.conclusion)"' 2>/dev/null)
if [ -z "$runs" ]; then echo "Merge refused: PR $num has no checks yet." >&2; exit 2; fi
bad=$(echo "$runs" | grep -Ev ' completed (success|skipped|neutral)$')
if [ -n "$bad" ]; then echo "Merge refused: not every check on PR $num has passed:" >&2; echo "$bad" >&2; exit 2; fi
exit 0
