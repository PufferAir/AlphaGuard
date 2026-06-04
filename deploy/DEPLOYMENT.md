# AlphaGuard — VM Deployment Guide

Covers provisioning a cloud VM, uploading the repo, running the bootstrap, and enabling the daily incremental sync.

---

## Prerequisites (local machine)

- `ssh` access to the VM
- `rsync` installed locally
- The `.env` values you will fill in (SEC user-agent email, ClickHouse host)

---

## Step 1 — Provision the VM

Minimum spec for the ~30 GB EDGAR archive:

| Resource   | Minimum        | Notes                                      |
|------------|----------------|--------------------------------------------|
| OS         | Ubuntu 22.04 LTS | `setup_vm.sh` targets this                |
| CPU        | 2 vCPU         | Parsing uses `os.cpu_count()` workers      |
| RAM        | 4 GB           | edgartools bulk index fits in memory       |
| OS disk    | 20 GB          | System + Python venv only                  |
| Data disk  | 100 GB+        | Mount separately — EDGAR archive + Parquet |

**AWS:** `t3.medium` + 100 GB `gp3` EBS volume  
**GCP:** `e2-medium` + 100 GB Persistent Disk (standard)  
**DigitalOcean:** `s-2vcpu-4gb` + 100 GB Block Storage volume

---

## Step 2 — Mount the data disk (on the VM)

```bash
# Find the device name (usually /dev/xvdf on AWS, /dev/sdb on GCP/DO)
lsblk

# Format and mount (one-time only — skip if already formatted)
sudo mkfs.ext4 /dev/xvdf
sudo mkdir -p /data
sudo mount /dev/xvdf /data

# Make the mount persistent across reboots
echo '/dev/xvdf /data ext4 defaults,nofail 0 2' | sudo tee -a /etc/fstab
```

---

## Step 3 — Upload the code (from local machine)

Replace `<VM_IP>` with your VM's public IP and `<REPO_DIR>` with the local path to this repo.

```bash
rsync -avz --exclude '.git' --exclude '__pycache__' --exclude '*.pyc' \
    <REPO_DIR>/ \
    ubuntu@<VM_IP>:/opt/alphaguard-repo/
```

---

## Step 4 — Run the bootstrap script (on the VM)

```bash
ssh ubuntu@<VM_IP>
sudo bash /opt/alphaguard-repo/deploy/setup_vm.sh
```

The script is idempotent — safe to re-run after code updates. It will:

- Install Python 3.11
- Install ClickHouse server and client (from the official apt repository), enable and start the service, and wait until it is accepting connections before proceeding
- Create a `alphaguard` system user (no login shell)
- Create `/data/edgar` and `/data/parquet` and set ownership
- Build a venv at `/opt/alphaguard` and `pip install -e .`
- Install systemd units: `alphaguard-sync.service`, `alphaguard-sync-incremental.service`, `alphaguard-sync-incremental.timer`, `alphaguard-pipeline.service`
- Install helper scripts: `/usr/local/bin/alphaguard-incremental-sync`, `/usr/local/bin/alphaguard-run-tests`

---

## Step 5 — Fill in the env file (on the VM)

```bash
sudo vim /etc/alphaguard/env
```

**Required values to set:**

```bash
# SEC Terms of Service — must be your real email or you will be rate-limited/blocked
SEC_USER_AGENT="AlphaGuard/1.0 your-email@example.com"

# ClickHouse host — localhost if co-located, or internal IP of a separate node
CLICKHOUSE_HOST=localhost
```

The other defaults (`EDGAR_DATA_DIR=/data/edgar`, `PARQUET_OUTPUT_DIR=/data/parquet`) match the disk mounted in Step 2 and do not need to change unless you used a different mount point.

Full reference: `deploy/.env.production.example`

---

## Step 6 — Run the initial full sync (~30 GB, 2–6 hours)

```bash
sudo systemctl start alphaguard-sync
sudo journalctl -u alphaguard-sync -f          # tail logs live
```

Wait for the service to reach `exited (status=0/SUCCESS)` before continuing.

---

## Step 7 — Run the full pipeline (sync → parse → write → load)

Run the complete Phase 1 pipeline. Stage 1 re-syncs EDGAR idempotently (fast, no re-downloads), then Stages 2–4 parse all filings, write Parquet partitions, and load them into ClickHouse:

```bash
sudo systemctl start alphaguard-pipeline
sudo journalctl -u alphaguard-pipeline -f      # tail logs live
```

Wait for `exited (status=0/SUCCESS)`. The final log line will contain a JSON `PipelineResult` with `load.rows_inserted > 0`.

---

## Step 8 — Run integration tests

Verify all acceptance criteria automatically:

```bash
sudo /usr/local/bin/alphaguard-run-tests
```

This script exports the production env vars, activates the venv, and runs `pytest tests/ -v --tb=short` from the repo. The 7 integration tests that were previously skipped (`TestPhase1Integration` × 3, `TestClickHouseIntegration` × 4) will now execute against the live ClickHouse instance.

Expected: **95 tests pass, 0 fail.**

---

## Step 9 — Acceptance criteria verification (manual)

```bash
clickhouse-client
```

```sql
-- 1. Confirm data was loaded
SELECT count() FROM alphaguard.filings FINAL;

-- 2. PIT correctness: must return only rows with filing_date before 2020
SELECT count() FROM alphaguard.filings WHERE filing_date < '2020-01-01';

-- 3. Spot-check 5 known tickers against EDGAR web UI
--    Confirm filing_date matches SEC publication date for each ticker's most recent 10-K.
SELECT ticker, filing_date, form_type
FROM alphaguard.filings FINAL
WHERE ticker IN ('AAPL', 'MSFT', 'KO', 'JPM', 'BRK-B')
ORDER BY ticker, filing_date DESC
LIMIT 25;
```

---

## Step 10 — Idempotency check

Run the pipeline a second time and confirm the row count is unchanged (ReplacingMergeTree dedup):

```bash
# Record count before
clickhouse-client --query "SELECT count() FROM alphaguard.filings FINAL"

# Re-run pipeline
sudo systemctl start alphaguard-pipeline
sudo journalctl -u alphaguard-pipeline -f

# Confirm count unchanged
clickhouse-client --query "SELECT count() FROM alphaguard.filings FINAL"
```

---

## Step 11 — Enable the daily incremental sync

```bash
sudo systemctl enable --now alphaguard-sync-incremental.timer

# Verify it is scheduled
sudo systemctl list-timers alphaguard-sync-incremental.timer
```

The timer fires daily at **02:00 UTC** with a ±10 min random jitter. On each run it reads
`/var/lib/alphaguard/last_sync_date`, passes it as `--since-date` to `alphaguard-sync`
(submissions-only, ~1–2 GB), then updates the state file on success.

If the VM was off at 02:00, `Persistent=true` causes the timer to fire on next boot instead
of skipping the run.

---

## Operational reference

### Service status

```bash
sudo systemctl status alphaguard-sync
sudo systemctl status alphaguard-pipeline
sudo systemctl status alphaguard-sync-incremental
sudo systemctl status alphaguard-sync-incremental.timer
sudo systemctl status clickhouse-server
```

### Logs

```bash
# Full EDGAR sync logs
sudo journalctl -u alphaguard-sync --since today

# Full pipeline logs (parse + write + load)
sudo journalctl -u alphaguard-pipeline --since today

# Incremental sync logs
sudo journalctl -u alphaguard-sync-incremental --since today

# Follow live
sudo journalctl -u alphaguard-sync -f
sudo journalctl -u alphaguard-pipeline -f
```

### Manual incremental run (for testing)

```bash
sudo systemctl start alphaguard-sync-incremental
sudo journalctl -u alphaguard-sync-incremental -f
```

### State file (last successful incremental run date)

```bash
cat /var/lib/alphaguard/last_sync_date
```

### Re-run full sync (after a long gap or fresh data disk)

```bash
sudo systemctl start alphaguard-sync
```

### Re-deploy code after local changes

```bash
# From local machine
rsync -avz --exclude '.git' --exclude '__pycache__' --exclude '*.pyc' \
    <REPO_DIR>/ ubuntu@<VM_IP>:/opt/alphaguard-repo/

# On the VM — reinstall the package into the venv
sudo /opt/alphaguard/bin/pip install -q -e /opt/alphaguard-repo
```

---

## File layout on the VM

```
/opt/alphaguard/              Python venv + installed package
/opt/alphaguard-repo/         Cloned repo (source of truth)
/usr/local/bin/alphaguard-incremental-sync   Incremental sync wrapper
/usr/local/bin/alphaguard-run-tests          Integration test runner
/etc/alphaguard/env           Runtime env vars (secrets live here)
/data/edgar/                  SEC EDGAR bulk archive (~30 GB)
/data/parquet/                Parsed Parquet output (Phase 1 CL 3+)
/var/lib/alphaguard/          State files (last_sync_date)
/etc/systemd/system/          alphaguard-sync.service              (EDGAR download only)
                              alphaguard-pipeline.service          (full pipeline: sync→parse→write→load)
                              alphaguard-sync-incremental.service  (daily submissions-only sync)
                              alphaguard-sync-incremental.timer    (triggers at 02:00 UTC)
```
