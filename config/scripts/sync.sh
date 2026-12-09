#!/usr/bin/env bash
# sync.sh — snapshot live ERPNext customizations into this repo and push to Gitea.
#
# Runs every 5 minutes from cron. Safe to run by hand at any time.
#   1. export DB customizations (DocTypes, Custom Fields, Scripts, Item Attributes,
#      Property Setters, master data) from the running stack
#   2. mirror the source-of-truth setup scripts from ~/Jimi/ErpNext/setup
#   3. commit if anything changed
#   4. push to origin/main if the remote is reachable
#
# Exit codes: 0 = ok/no-op, 1 = export or git failure, 2 = push failed (repo missing or auth)

set -uo pipefail

REPO="/home/monksorlo/erpnext"
SRC_SETUP="/home/monksorlo/Jimi/ErpNext/setup"
SRC_DOC="/home/monksorlo/Jimi/ErpNext/erpnext_color_modeling.md"
SITE="frontend"
CONTAINER="erpnext-backend-1"
LOG_DIR="$REPO/var"
LOG="$LOG_DIR/sync.log"

mkdir -p "$LOG_DIR" "$REPO/state" "$REPO/setup" "$REPO/docs"

exec 9>"$LOG_DIR/sync.lock"
if ! flock -n 9; then
    echo "[$(date -Iseconds)] skip: previous sync still running" >>"$LOG"
    exit 0
fi

log() { echo "[$(date -Iseconds)] $*" | tee -a "$LOG"; }

# --- 1. export customization state from the live stack ----------------------
if ! docker inspect -f '{{.State.Running}}' "$CONTAINER" 2>/dev/null | grep -q true; then
    log "ERROR: container $CONTAINER is not running"; exit 1
fi

docker exec "$CONTAINER" rm -rf /tmp/erpnext_export >/dev/null 2>&1
docker exec "$CONTAINER" mkdir -p /tmp/erpnext_export/out >/dev/null 2>&1
docker cp "$REPO/scripts/export_state.py" "$CONTAINER:/tmp/erpnext_export/export_state.py" >/dev/null

export_out=$(printf '%s\n' \
    "import runpy; runpy.run_path('/tmp/erpnext_export/export_state.py')" \
    | docker exec -i -e ERP_STATE_DIR=/tmp/erpnext_export/out "$CONTAINER" \
        bench --site "$SITE" console 2>&1)

if ! grep -q EXPORT_OK <<<"$export_out"; then
    log "ERROR: state export failed"
    echo "$export_out" | tail -25 >>"$LOG"
    exit 1
fi

rm -rf "$REPO/state"
mkdir -p "$REPO/state"
docker cp "$CONTAINER:/tmp/erpnext_export/out/." "$REPO/state/" >/dev/null 2>&1
docker exec "$CONTAINER" rm -rf /tmp/erpnext_export >/dev/null 2>&1

# --- 2. mirror source-of-truth scripts + design doc -------------------------
if [ -d "$SRC_SETUP" ]; then
    rsync -a --delete --exclude '__pycache__' "$SRC_SETUP/" "$REPO/setup/"
fi
[ -f "$SRC_DOC" ] && cp "$SRC_DOC" "$REPO/docs/erpnext_color_modeling.md"

# --- 3. commit --------------------------------------------------------------
cd "$REPO" || { log "ERROR: repo path missing"; exit 1; }

git add -A 2>>"$LOG"
if git diff --cached --quiet; then
    log "no changes"
else
    changed=$(git diff --cached --name-only | head -8 | tr '\n' ' ')
    git commit -q -m "auto: erpnext config snapshot $(date -Iseconds)

changed: ${changed:-none}" 2>>"$LOG"
    log "committed $(git rev-parse --short HEAD) ($(git diff-tree --no-commit-id --name-only -r HEAD | wc -l) files)"
fi

# --- 4. push (also catches commits left over from a failed earlier push) ----
if ! git remote get-url origin >/dev/null 2>&1; then
    log "WARN: no origin remote configured; commit kept locally"
    exit 2
fi

# Nothing to do if the remote already has our HEAD.
git fetch -q origin 2>/dev/null || true
if git rev-parse --verify -q refs/remotes/origin/main >/dev/null 2>&1 \
   && [ "$(git rev-list --count origin/main..HEAD)" = "0" ]; then
    log "origin/main up to date"
    exit 0
fi

if push_out=$(git push origin HEAD:main 2>&1); then
    log "pushed $(git rev-parse --short HEAD) -> origin/main"
else
    log "WARN: push failed: $(echo "$push_out" | tail -3 | tr '\n' ' ')"
    exit 2
fi
