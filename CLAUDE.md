# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

**AlphaGuard-US** is a fundamental-driven US equities automated trading system that systematically codifies Warren Buffett's value investing philosophy. See `design/00_AlphaGuard_project_designdoc.md` for the full spec (Status: Approved).

## Architecture

The system is a three-stage decoupled pipeline:

```
SEC EDGAR Bulk Feeds
  → (edgartools) Offshore Ingestion VPS
  → (PyArrow + lxml multiprocessing) Point-in-Time Parquet blocks
  → (rsync) ClickHouse (local columnar DB)
  → Backtester / Live Strategy Selector
  → IBKR Execution Daemon ↔ IB Gateway/TWS API
```

**Phase 1 (MVP):** `edgartools` bulk sync for S&P 500 universe, 10-year rolling history → local Parquet partition matrix.  
**Phase 2 (Backtesting):** Cross-sectional portfolio optimizer with sector caps (≤25% per GICS), PIT-compliant backtest vs SPY.  
**Phase 3 (Live Execution):** Async IBKR execution engine with TWAP/VWAP order legs, self-healing connection loop.

### Key Design Decisions

- **Bulk local storage over ad-hoc ticker queries** — avoids SEC rate limits (10 req/s), provides native survivorship-bias protection via de-listed/acquired/bankrupt ticker history.
- **ClickHouse over PostgreSQL** — columnar layout gives 100×+ speedup on cross-sectional queries (3,000 tickers × 40 metrics per trade day).
- **IBKR regulatory snapshots (`reqMktData` param 5=True)** over continuous streaming — $0.01/snapshot vs. multi-hundred-dollar monthly exchange feed subscriptions; adequate for quarterly rebalancing frequency.

### Critical Constraints

- **Point-in-Time (PIT) compliance:** Backtester at trade date `T` must only see filings with `filing_date < T`. Any join or lookup that breaks this is a look-ahead bias bug.
- **IB Gateway rate limiting:** Enforce ≥11ms spacer between sequential `EClient` calls via a thread-safe token bucket to avoid `Pacing Violation` disconnects.
- **IB Gateway daily reset:** Connection manager must implement a heartbeat loop that reconnects every 30s on error codes like `504: Not Connected`.
- **XBRL non-standardization:** Ingest parser must soft-fail via `try-except` with `logging.warning` on malformed custom taxonomy tags — never crash the pipeline.

---

## Development Environment

**Conda environment name:** `alphaguard` | **Python:** 3.11

```bash
# One-time setup
conda env create -f environment.yml

# Every session
conda activate alphaguard

# After pyproject.toml exists (CL 1 onwards), install the package in editable mode
pip install -e .

# If environment.yml changes (new deps added)
conda env update -f environment.yml --prune
```

`environment.yml` uses Tsinghua mirrors (`mirrors.tuna.tsinghua.edu.cn`) for all conda channels. Pip packages are installed directly from PyPI.

**Import note:** `edgartools` installs as the package `edgar` — use `import edgar`, not `import edgartools`.

### Running Phase 1

Two entry points; both read config from `.env` / environment variables (see `.env.example`):

```bash
# Full pipeline: sync → parse → write → load (CL 5 orchestrator)
python -m alphaguard.pipeline.phase1

# Sync-only (used by the systemd timers in deploy/)
alphaguard-sync                                  # full bulk pull
alphaguard-sync --since-date 2026-05-01          # incremental
```

`deploy/` contains the VM bootstrap script and systemd unit/timer files for the offshore ingestion VPS; see `deploy/DEPLOYMENT.md` for the provisioning runbook.

---

## Development Process (Google-Style)

**The mandatory sequence for every feature: Design Doc → Approval → Code (CL by CL).**

Never write code for a feature until its feature-level design doc is approved.

### Step 1 — Write a Feature Design Doc

Before any implementation, create a design doc in `design/` using the template at `design_template/02-Feature_design_doc.md`.

The doc must include:
- **Objective** — a clear, testable goal
- **Context & Dependencies** — what it depends on and what it unblocks
- **API Contract** — all new Pydantic models with fields/types/validators, all new public function signatures with args, return types, and exceptions
- **CL Breakdown** — decompose the feature into 3–5 CLs, each with: files changed, single responsibility, which tests validate it, and a review gate checklist
- **Data Model Diagram** — ASCII diagram of model relationships
- **Integration Points** — how it connects to adjacent phases/layers
- **Database Schema** — any new ClickHouse tables, fields, indexes
- **Acceptance Criteria** — must include: all CLs merged + tests passing, >80% coverage, `ruff check` + `mypy --strict` clean, `CL_LOG.md` updated

### Step 2 — Get the Design Doc Approved

Do not proceed to coding until the design doc status is changed to **Approved**. Treat approval as a hard gate.

### Step 3 — Implement CL by CL

After approval, implement the feature one CL at a time in the order defined in the design doc. Each CL must:

- Have a **single responsibility** — one topic only
- Stay within **~200 lines** of change
- Be **atomic** — safe to revert independently without breaking other functionality
- Include **both feature code and test code** in the same CL
- Pass `ruff check .` and `mypy --strict .` before submission
- Achieve **>80% coverage** on newly added code
- Have a CL description that states **what** changed and **why** (reference the design doc and any bug IDs)

Log every merged CL in `CL_LOG.md` (create it at the repo root on the first CL).

### Step 4 — CL Review Gates

Each CL requires three approvals (can be one person covering all three):

1. **LGTM** — code correctness and logic
2. **Owners** — change aligns with the phase's architectural direction
3. **Readability** — follows Python style guide and project conventions

---

## Quality Gates

Run before every CL submission:

```bash
ruff check .
mypy --strict .
```

Test coverage target: **>80%** on new code per CL.

---

## Secrets and Credentials

IBKR account IDs, TWS port numbers, and SEC HTTP `User-Agent` strings must **never** be hardcoded. Load exclusively via `os.getenv` from an untracked `.env` file.

---

## Design Doc Templates

- `design_template/01-project_design_doc.md` — project-level design doc template
- `design_template/02-Feature_design_doc.md` — feature-level design doc template
- `design_template/04-CL_changelist_template.md` — CL description standards
