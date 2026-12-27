#!/usr/bin/env bash
# KNIGHT daily republish (runs on-prem, from cron).
#
#   1. Process the recent months into KNIGHT's database with the pinned HAPI
#      engine: Landsat for the last 3 months (Collection 2 Level-2 scenes appear
#      2-4 weeks after acquisition), Sentinel-2 for the last 2. The engine skips
#      a month whose inputs and outputs are unchanged, so most days only the
#      current month does any work. Landsat condition ends in 2016: not polled.
#   2. Rebuild the decade water maps (the 2020s decade grows each month).
#   3. Render new or changed map images, make the slim database snapshot.
#   4. Ship both to the web server, swap the database in, restart, health-check.
#
# A month that fails is logged and retried the next day; nothing is filled in.
# Needs KNIGHT_DEPLOY_HOST (ssh target, e.g. root@host), set in the crontab
# line, not in this tracked file.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$(pwd)
PY=${KNIGHT_PYTHON:-/home/elgabry/venvs/ai-gpu/bin/python}
HOST=${KNIGHT_DEPLOY_HOST:?set KNIGHT_DEPLOY_HOST to the web server ssh target}
REMOTE=/opt/knight
SSH="ssh -o BatchMode=yes -o ConnectTimeout=30"
MIN_FREE_GB=${KNIGHT_MIN_FREE_GB:-3}

exec 9>"$ROOT/data/.daily_republish.lock"
if ! flock -n 9; then
    echo "$(date -u +%FT%TZ) another republish (or a manual run) holds the lock; skipping"
    exit 0
fi

log() { echo "$(date -u +%FT%TZ) $*"; }

free_gb=$(df -P --block-size=1G "$ROOT/data" | awk 'NR==2 {print $4}')
if [ "$free_gb" -lt "$MIN_FREE_GB" ]; then
    log "ABORT: only ${free_gb} GB free on the data disk (need ${MIN_FREE_GB})"
    exit 75
fi

from3=$(date -u -d "$(date -u +%Y-%m-15) -2 months" +%Y-%m)
from2=$(date -u -d "$(date -u +%Y-%m-15) -1 month" +%Y-%m)
to=$(date -u +%Y-%m)

status=0
log "landsat $from3..$to"
"$PY" scripts/backfill_history.py --dataset landsat --from "$from3" --to "$to" || status=1
log "sentinel2 $from2..$to"
"$PY" scripts/backfill_history.py --dataset sentinel2 --from "$from2" --to "$to" || status=1

log "decade maps"
"$PY" scripts/build_change_maps.py
log "render"
"$PY" scripts/render_knight_maps.py --incremental > data/render.out
grep -E "reused" data/render.out
log "snapshot"
"$PY" scripts/publish_knight_db.py

log "deploy to the web server"
rsync -az -e "$SSH" data/publish/knight_lakes.sqlite "$HOST:$REMOTE/data/knight_lakes.sqlite.new"
rsync -az -e "$SSH" data/maps/ "$HOST:$REMOTE/data/maps/"
$SSH "$HOST" "set -e
  cd $REMOTE/data && mv knight_lakes.sqlite.new knight_lakes.sqlite
  chown -R knight:knight $REMOTE/data
  systemctl restart knight-observatory
  sleep 3
  systemctl is-active --quiet knight-observatory
  code=\$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8090/manzala.html)
  [ \"\$code\" = 401 ] || { echo \"health check: expected 401 from the gate, got \$code\"; exit 1; }
  curl -sf http://127.0.0.1:8090/healthz >/dev/null"
log "deployed; processing status=$status (1 = a month failed, retried tomorrow)"
exit $status
