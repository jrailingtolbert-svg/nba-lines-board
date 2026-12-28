#!/usr/bin/env bash
# Publish only the immutable observations completed by this capture group.
set -euo pipefail
[ "$#" -gt 0 ] || exit 0
ROOT=$(git rev-parse --show-toplevel)
cd "$ROOT"
tmp=$(mktemp -d)
work="$tmp/archive"
cleanup() {
  if [ -d "$work" ]; then git worktree remove --force "$work" || true; fi
  rmdir "$tmp" || true
}
trap cleanup EXIT
for p in "$@"; do
  if [[ ! "$p" =~ ^state/near_close/[0-9]{4}-[0-9]{2}-[0-9]{2}/[A-Z]{3}@[A-Z]{3}(-T(60|15|3))?(\.missed)?\.json$ ]] || [ ! -f "$p" ]; then
    echo "Unexpected capture path: $p" >&2; exit 1
  fi
done
for attempt in 1 2 3 4; do
  git fetch --depth=1 origin pre-tip-archive
  git worktree add --detach "$work" FETCH_HEAD
  for p in "$@"; do
    if [ ! -e "$work/$p" ]; then
      mkdir -p "$(dirname "$work/$p")"
      cp "$ROOT/$p" "$work/$p"
      git -C "$work" add "$p"
    fi
  done
  if git -C "$work" diff --cached --quiet; then exit 0; fi
  git -C "$work" -c user.name='github-actions[bot]' -c user.email='41898282+github-actions[bot]@users.noreply.github.com' commit -m 'Archive timed NBA pre-tip market observations'
  if git -C "$work" push origin HEAD:pre-tip-archive; then exit 0; fi
  git worktree remove --force "$work"
  sleep "$((attempt * 2))"
done
exit 1
