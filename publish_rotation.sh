#!/usr/bin/env bash
set -euo pipefail
for attempt in 1 2 3; do
  if git push origin HEAD:main; then exit 0; fi
  git fetch origin main
  # Never overwrite a concurrent edit to a snapshot, or publish results from changed code.
  base=$(git merge-base HEAD origin/main)
  if git diff --name-only "$base" origin/main | grep -Ev '^rotation_data/(live|plus|paper)/' | grep -q .; then
    echo 'PUBLISH_ABORT: upstream non-snapshot changes; rerun from latest main'; exit 1
  fi
  if comm -12 <(git diff --name-only "$base" HEAD | sort) <(git diff --name-only "$base" origin/main | sort) | grep -q .; then
    echo 'PUBLISH_ABORT: concurrent snapshot edit; rerun from latest main'; exit 1
  fi
  if ! git rebase origin/main; then git rebase --abort; exit 1; fi
  sleep "$attempt"
done
exit 1
