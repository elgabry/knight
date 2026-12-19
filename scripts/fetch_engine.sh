#!/usr/bin/env bash
# Check out the HAPI engine at the commit pinned in engine.lock into engine/hapi
# (gitignored). Re-run after bumping engine.lock.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
REPO="$(sed -nE 's/^repository *= *//p' "$ROOT/engine.lock")"
COMMIT="$(sed -nE 's/^commit *= *//p' "$ROOT/engine.lock")"
DEST="$ROOT/engine/hapi"
[[ -d "$DEST/.git" ]] || git clone --quiet --filter=blob:none "$REPO" "$DEST"
git -C "$DEST" fetch --quiet origin
git -C "$DEST" -c advice.detachedHead=false checkout --quiet "$COMMIT"
echo "HAPI engine at $(git -C "$DEST" rev-parse HEAD) in $DEST"
