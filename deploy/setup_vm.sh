#!/usr/bin/env bash
# deploy/setup_vm.sh — Idempotent bootstrap for AlphaGuard on Ubuntu 22.04 LTS.
# Run as root (or with sudo) on a fresh VM.
# Usage: sudo ./deploy/setup_vm.sh
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
VENV_DIR="/opt/alphaguard"
ALPHAGUARD_USER="alphaguard"
CONFIG_DIR="/etc/alphaguard"
STATE_DIR="/var/lib/alphaguard"
DATA_DIR="/data"
SYSTEMD_DIR="/etc/systemd/system"

log() { echo "[setup] $*"; }

# ---------------------------------------------------------------------------
# 1. System packages
# ---------------------------------------------------------------------------
log "Updating apt and installing Python 3.11..."
apt-get update -qq
# software-properties-common provides add-apt-repository
apt-get install -y -qq software-properties-common
# deadsnakes PPA provides stable 3.11.x releases; the default Ubuntu 22.04 apt
# repo ships 3.11.0rc1 which breaks edgartools' version-string parser.
add-apt-repository -y ppa:deadsnakes/ppa
apt-get update -qq
apt-get install -y -qq python3.11 python3.11-venv python3.11-dev build-essential

# ---------------------------------------------------------------------------
# 2. ClickHouse server
# ---------------------------------------------------------------------------
if ! command -v clickhouse-server &>/dev/null; then
    log "Installing ClickHouse server..."
    apt-get install -y -qq apt-transport-https ca-certificates curl gnupg

    # Add official ClickHouse apt repository (idempotent).
    ARCH="$(dpkg --print-architecture)"
    KEYRING="/usr/share/keyrings/clickhouse-keyring.gpg"
    if [ ! -f "$KEYRING" ]; then
        # Discover the latest keyring package from the directory listing so the
        # script is not pinned to a specific version that may be removed from CDN.
        # Pattern includes hyphens to match Debian revision suffixes (e.g. 2023.8.15.15114-1).
        LATEST_KEYRING="$(curl -fsSL 'https://packages.clickhouse.com/deb/pool/main/c/clickhouse-keyring/' \
            | grep -oE 'clickhouse-keyring_[0-9][0-9.+-]*_all\.deb' \
            | sort -V | tail -1)"
        if [ -z "$LATEST_KEYRING" ]; then
            echo "[setup] ERROR: Could not resolve latest ClickHouse keyring package." >&2
            exit 1
        fi
        curl -fsSL "https://packages.clickhouse.com/deb/pool/main/c/clickhouse-keyring/${LATEST_KEYRING}" \
            -o /tmp/clickhouse-keyring.deb
        dpkg -i /tmp/clickhouse-keyring.deb
        rm /tmp/clickhouse-keyring.deb
    fi

    if [ ! -f /etc/apt/sources.list.d/clickhouse.list ]; then
        echo "deb [signed-by=${KEYRING} arch=${ARCH}] https://packages.clickhouse.com/deb stable main" \
            > /etc/apt/sources.list.d/clickhouse.list
    fi

    apt-get update -qq
    DEBIAN_FRONTEND=noninteractive apt-get install -y -qq \
        clickhouse-server clickhouse-client
else
    log "ClickHouse already installed — skipping."
fi

# Enable and start; no-op if already active.
systemctl enable clickhouse-server
systemctl start  clickhouse-server

# Wait up to 60 s for ClickHouse to accept connections before continuing.
# Cold-start on a spinning-disk VM can exceed 30 s; 60 s is a safe upper bound.
log "Waiting for ClickHouse to become ready..."
for i in $(seq 1 60); do
    if clickhouse-client --query "SELECT 1" &>/dev/null; then
        log "ClickHouse is ready."
        break
    fi
    if [ "$i" -eq 60 ]; then
        echo "[setup] ERROR: ClickHouse did not start within 60 seconds." >&2
        exit 1
    fi
    sleep 1
done

# ---------------------------------------------------------------------------
# 3. System user
# ---------------------------------------------------------------------------
if ! id "$ALPHAGUARD_USER" &>/dev/null; then
    log "Creating system user: $ALPHAGUARD_USER"
    useradd --system --shell /usr/sbin/nologin --home-dir "$VENV_DIR" "$ALPHAGUARD_USER"
else
    log "User '$ALPHAGUARD_USER' already exists — skipping."
fi

# ---------------------------------------------------------------------------
# 4. Data directories
# ---------------------------------------------------------------------------
for dir in "$DATA_DIR/edgar" "$DATA_DIR/parquet"; do
    if [ ! -d "$dir" ]; then
        log "Creating directory: $dir"
        mkdir -p "$dir"
    fi
    chown "$ALPHAGUARD_USER:$ALPHAGUARD_USER" "$dir"
done

# ---------------------------------------------------------------------------
# 5. State directory (stores last_sync_date for incremental runs)
# ---------------------------------------------------------------------------
mkdir -p "$STATE_DIR"
chown "$ALPHAGUARD_USER:$ALPHAGUARD_USER" "$STATE_DIR"

# ---------------------------------------------------------------------------
# 6. Config directory
# ---------------------------------------------------------------------------
mkdir -p "$CONFIG_DIR"
if [ ! -f "$CONFIG_DIR/env" ]; then
    cp "$REPO_DIR/deploy/.env.production.example" "$CONFIG_DIR/env"
    chmod 640 "$CONFIG_DIR/env"
    chown root:"$ALPHAGUARD_USER" "$CONFIG_DIR/env"
    log "Copied env template to $CONFIG_DIR/env — EDIT IT BEFORE RUNNING THE SYNC."
else
    log "$CONFIG_DIR/env already exists — skipping copy."
fi

# ---------------------------------------------------------------------------
# 7. Python virtual environment
# ---------------------------------------------------------------------------
if [ ! -d "$VENV_DIR" ]; then
    log "Creating venv at $VENV_DIR..."
    python3.11 -m venv "$VENV_DIR"
fi

log "Installing Python dependencies..."
"$VENV_DIR/bin/pip" install --quiet --upgrade pip
"$VENV_DIR/bin/pip" install --quiet -r "$REPO_DIR/requirements.txt"
"$VENV_DIR/bin/pip" install --quiet -e "$REPO_DIR"
chown -R "$ALPHAGUARD_USER:$ALPHAGUARD_USER" "$VENV_DIR"

# ---------------------------------------------------------------------------
# 8. Helper scripts
# ---------------------------------------------------------------------------
install -m 755 "$REPO_DIR/deploy/run_incremental_sync.sh" /usr/local/bin/alphaguard-incremental-sync
install -m 755 "$REPO_DIR/deploy/run_integration_tests.sh" /usr/local/bin/alphaguard-run-tests

# ---------------------------------------------------------------------------
# 9. systemd units
# ---------------------------------------------------------------------------
for unit in alphaguard-sync.service alphaguard-sync-incremental.service alphaguard-sync-incremental.timer alphaguard-pipeline.service; do
    log "Installing systemd unit: $unit"
    cp "$REPO_DIR/deploy/$unit" "$SYSTEMD_DIR/$unit"
done

systemctl daemon-reload
log "systemd units installed."

# ---------------------------------------------------------------------------
# Done
# ---------------------------------------------------------------------------
cat <<EOF

==========================================================================
  AlphaGuard setup complete.

  Next steps:
    1. Edit the env file:
         sudo vim $CONFIG_DIR/env
       Set SEC_USER_AGENT to "AlphaGuard/1.0 your@email.com"
       Adjust EDGAR_DATA_DIR / PARQUET_OUTPUT_DIR if you mounted a separate volume.

    2. Run the initial FULL EDGAR sync (~30 GB, expect 2–6 hours):
         sudo systemctl start alphaguard-sync
         sudo journalctl -u alphaguard-sync -f

    3. After the sync completes, run the full pipeline (sync → parse → write → load).
       Note: the pipeline re-runs sync idempotently as Stage 1 before parsing.
         sudo systemctl start alphaguard-pipeline
         sudo journalctl -u alphaguard-pipeline -f

    4. Run the integration test suite to verify correctness:
         sudo /usr/local/bin/alphaguard-run-tests

    5. Enable daily incremental syncs:
         sudo systemctl enable --now alphaguard-sync-incremental.timer
         sudo systemctl list-timers alphaguard-sync-incremental.timer
==========================================================================
EOF
