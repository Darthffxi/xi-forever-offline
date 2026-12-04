#!/usr/bin/env bash
# Pull Hurami89/main under the personal Crystal Boy armory layer and push.
# Branch layout:
#   main     — mirror of upstream (force-updated)
#   personal — upstream + Crystal Boy phone sync commits
set -euo pipefail
cd "$(dirname "$0")/../.."

UPSTREAM_REMOTE="${UPSTREAM_REMOTE:-upstream}"
UPSTREAM_BRANCH="${UPSTREAM_BRANCH:-main}"
PERSONAL_BRANCH="${PERSONAL_BRANCH:-personal}"
ORIGIN_REMOTE="${ORIGIN_REMOTE:-origin}"

if ! git remote get-url "$UPSTREAM_REMOTE" >/dev/null 2>&1; then
  git remote add "$UPSTREAM_REMOTE" https://github.com/Hurami89/xi-forever-offline.git
fi

git fetch "$UPSTREAM_REMOTE" "$UPSTREAM_BRANCH"
git fetch "$ORIGIN_REMOTE" || true

git checkout -B main "$UPSTREAM_REMOTE/$UPSTREAM_BRANCH"
git push "$ORIGIN_REMOTE" main --force-with-lease || git push "$ORIGIN_REMOTE" main --force

git checkout -B "$PERSONAL_BRANCH" "$ORIGIN_REMOTE/$PERSONAL_BRANCH" 2>/dev/null \
  || git checkout -B "$PERSONAL_BRANCH"

if ! git rebase "$UPSTREAM_REMOTE/$UPSTREAM_BRANCH"; then
  echo "Rebase conflict on $PERSONAL_BRANCH — resolve, then: git add -A && git rebase --continue" >&2
  exit 1
fi

git push "$ORIGIN_REMOTE" "$PERSONAL_BRANCH" --force-with-lease || git push "$ORIGIN_REMOTE" "$PERSONAL_BRANCH" --force
echo "Synced kit personal branch onto upstream $UPSTREAM_BRANCH."
