#!/usr/bin/env bash
# deploy/run_integration_tests.sh — Run the full test suite (unit + integration).
# Installed by setup_vm.sh as /usr/local/bin/alphaguard-run-tests.
#
# Integration tests (TestPhase1Integration, TestClickHouseIntegration) are gated
# by @requires_ch and auto-enable when CLICKHOUSE_HOST is reachable. This script
# exports the production env vars so those tests run instead of being skipped.
#
# Usage (on the VM, after setup_vm.sh and the full pipeline have run):
#   sudo /usr/local/bin/alphaguard-run-tests
set -euo pipefail

ENV_FILE="/etc/alphaguard/env"
VENV_DIR="/opt/alphaguard"
REPO_DIR="/opt/alphaguard-repo"

if [ ! -f "$ENV_FILE" ]; then
    echo "[test] ERROR: $ENV_FILE not found. Run setup_vm.sh first." >&2
    exit 1
fi

# Export all vars from the env file into the current shell.
set -a
# shellcheck source=/dev/null
source "$ENV_FILE"
set +a

# Integration tests (TestPhase1Integration, TestClickHouseIntegration) use
# pytest's tmp_path fixture for Parquet dirs and isolated test databases
# (alphaguard_test_cl4 / alphaguard_test_cl5) — they do not read
# PARQUET_OUTPUT_DIR or CLICKHOUSE_DB from the environment. No env override
# is required for test isolation.
echo "[test] Targeting ClickHouse: ${CLICKHOUSE_HOST:-localhost}:${CLICKHOUSE_PORT:-9000}"
echo "[test] Running pytest..."

# Activate the venv so pytest and all dependencies resolve correctly.
# shellcheck source=/dev/null
source "$VENV_DIR/bin/activate"

cd "$REPO_DIR"
pytest tests/ -v --tb=short

echo "[test] Done."
