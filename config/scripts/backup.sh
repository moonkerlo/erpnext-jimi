#!/usr/bin/env bash
# backup.sh — daily ERPNext backup (DB + files) copied out of the docker volume.
#
# Backups are NOT in git (binary, large). They are the last line of defence:
#   container: /home/frappe/frappe-bench/sites/frontend/private/backups/
#   host:      /home/monksorlo/Jimi/ErpNext/backups/backups/
#
# Retention: 30 days on the host.

set -uo pipefail

REPO="/home/monksorlo/erpnext"
DEST="/home/monksorlo/Jimi/ErpNext/backups/backups"
SITE="frontend"
CONTAINER="erpnext-backend-1"
KEEP_DAYS=30
LOG_DIR="$REPO/var"
LOG="$LOG_DIR/backup.log"

mkdir -p "$LOG_DIR" "$DEST"

log() { echo "[$(date -Iseconds)] $*" | tee -a "$LOG"; }

if ! docker inspect -f '{{.State.Running}}' "$CONTAINER" 2>/dev/null | grep -q true; then
    log "ERROR: container $CONTAINER is not running"; exit 1
fi

stamp=$(date +%Y%m%d_%H%M%S)
if ! out=$(docker exec "$CONTAINER" bench --site "$SITE" backup --with-files 2>&1); then
    log "ERROR: bench backup failed: $(echo "$out" | tail -3 | tr '\n' ' ')"
    exit 1
fi

# Copy exactly the files reported by bench (paths are in its summary output).
files=$(grep -oE '/home/frappe/frappe-bench/sites/[^ ]+/private/backups/[^ ]+' <<<"$out" | sort -u)
if [ -z "$files" ]; then
    log "ERROR: could not parse backup paths from bench output"
    echo "$out" | tail -5 >>"$LOG"
    exit 1
fi

while read -r f; do
    [ -n "$f" ] && docker cp "$CONTAINER:$f" "$DEST/" >/dev/null 2>&1
done <<<"$files"

count=$(wc -l <<<"$files")
size=$(du -sh "$DEST" | cut -f1)
log "backup ${stamp}: ${count} files copied, host backup dir ${size}"

find "$DEST" -maxdepth 1 -type f -mtime +"$KEEP_DAYS" -delete
log "pruned host backups older than ${KEEP_DAYS}d"
