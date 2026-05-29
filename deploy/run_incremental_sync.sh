#!/usr/bin/env bash
# Wrapper called by alphaguard-sync-incremental.service.
# Reads the last sync date from a state file, runs an incremental sync,
# and updates the state file on success.
set -euo pipefail

STATE_FILE="/var/lib/alphaguard/last_sync_date"
SYNC_BIN="/opt/alphaguard/bin/alphaguard-sync"

if [ -f "$STATE_FILE" ]; then
    SINCE_DATE="$(cat "$STATE_FILE")"
else
    # No state file: default to 7 days ago so the first incremental run catches
    # any filings that may have appeared since the initial full sync.
    SINCE_DATE="$(date -u -d '7 days ago' '+%Y-%m-%d' 2>/dev/null \
        || date -u -v-7d '+%Y-%m-%d')"  # macOS fallback (testing only)
fi

echo "[incremental-sync] Running since_date=$SINCE_DATE"
"$SYNC_BIN" --since-date "$SINCE_DATE"

# Update state file to today's date on success.
date -u '+%Y-%m-%d' > "$STATE_FILE"
echo "[incremental-sync] Updated $STATE_FILE to $(cat "$STATE_FILE")"
