#!/bin/sh
# Turns on this clone's hooks (the pre-push guard and the commit-msg chain): sh tooling/ganchos.sh
# core.hooksPath is shared by every worktree and git resolves a relative one in each worktree's own
# root, so a worktree on an older branch would have no hooks at all. It points at the main
# checkout's .githooks by absolute path instead.
set -eu
common="$(git rev-parse --path-format=absolute --git-common-dir)"
hooks="$(dirname "$common")/.githooks"
test -x "$hooks/pre-push" || { echo "ganchos: $hooks/pre-push is missing or not executable" >&2; exit 1; }
git config core.hooksPath "$hooks"
echo "core.hooksPath = $(git config --get core.hooksPath)"
