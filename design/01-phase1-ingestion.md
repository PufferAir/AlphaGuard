# Phase 1: SEC EDGAR Bulk Ingestion Pipeline — Design Doc

**Date:** 2026-05-28
**Status:** Approved
**Approved by:** Quant Architecture Team
**Approval Date:** 2026-05-28
**Phase Duration:** 4–6 days

---

## Overview

Phase 1 establishes the data foundation for the entire AlphaGuard-US system. It delivers a fully automated, idempotent pipeline that bulk-syncs the SEC EDGAR archive, parses XBRL financial statements for the full SEC universe (~10,000 companies), and persists results as a Point-in-Time compliant Parquet + ClickHouse layer.

**Objective:** After this phase, any downstream consumer can query the local ClickHouse `filings` table with `WHERE filing_date < {trade_date}` and receive a PIT-compliant cross-sectional slice of fundamental data for any date in the 10-year historical window.

---

## Context & Dependencies

- **Depends on:** Local ClickHouse instance running, local NVMe with ≥50GB free (30GB SEC archive + Parquet output), `edgartools` installed
- **Enables:** Phase 2 — Moat Factor Engine & Backtester (queries `filings` table)
- **Blocks:** Phase 2 cannot start until the `filings` table is populated and PIT queries are validated

---

## API Contract

### Pydantic Models (`alphaguard/models/financials.py`)

```python
from datetime import date
from pydantic import BaseModel


class FilingMetadata(BaseModel):
    cik: str
    ticker: str
    company_name: str
    form_type: str        # "10-K" or "10-Q"
    filing_date: date     # SEC publication date — the PIT key
    period_end: date      # Fiscal period end date


class IncomeStatement(BaseModel):
    revenue: float | None = None
    gross_profit: float | None = None
    operating_income: float | None = None
    net_income: float | None = None


class BalanceSheet(BaseModel):
    total_assets: float | None = None
    total_liabilities: float | None = None
    total_equity: float | None = None
    retained_earnings: float | None = None


class CashFlowStatement(BaseModel):
    operating_cf: float | None = None
    capex: float | None = None    # Stored as positive value (absolute magnitude)


class ParsedFiling(BaseModel):
    metadata: FilingMetadata
    income_statement: IncomeStatement
    balance_sheet: BalanceSheet
    cash_flow: CashFlowStatement


class SyncResult(BaseModel):
    # Bulk sync operates on the EDGAR archive, not per-filing.
    # `archive_bytes_downloaded` is total bytes pulled from SEC this run.
    # `index_entries_added` is the count of new rows in the submissions index after sync.
    archive_bytes_downloaded: int
    index_entries_added: int
    errors: list[str]


class LoadResult(BaseModel):
    rows_inserted: int
    rows_skipped: int
    errors: list[str]


class PipelineResult(BaseModel):
    sync: SyncResult
    parsed: int
    parse_failures: int
    load: LoadResult
```

### Config (`alphaguard/config.py`)

```python
from pathlib import Path
from pydantic import BaseModel
import os


class Phase1Config(BaseModel):
    edgar_data_dir: Path        # EDGAR_DATA_DIR env var
    parquet_output_dir: Path    # PARQUET_OUTPUT_DIR env var
    clickhouse_host: str        # CLICKHOUSE_HOST env var
    clickhouse_port: int        # CLICKHOUSE_PORT env var, default 9000
    clickhouse_db: str          # CLICKHOUSE_DB env var, default "alphaguard"
    sec_user_agent: str         # SEC_USER_AGENT env var (required by SEC ToS)
    workers: int                # PARSE_WORKERS env var, default = os.cpu_count()
    lookback_years: int = 10    # filings older than (today - lookback_years) are skipped


def load_phase1_config() -> Phase1Config:
    """Load config from environment. Raises ValueError on missing required vars."""
```

### Functions & Methods

```python
# alphaguard/ingestion/downloader.py
def sync_bulk_edgar(
    data_dir: Path,
    sec_user_agent: str,
    since_date: date | None = None,
) -> SyncResult:
    """Sync SEC EDGAR bulk submissions archive to data_dir.

    Uses edgartools bulk download. If since_date is provided, only fetches
    index entries whose SEC filing publication date (NOT index modification
    time) is >= since_date. This matches the semantics Phase 2 cares about:
    a filing's `filing_date` is the PIT key, so incremental sync must be
    keyed off the same field. Re-indexed/amended filings published before
    since_date are skipped — the loader will pick up amendments separately
    via ReplacingMergeTree dedup on subsequent full syncs if needed.

    Raises:
        ConnectionError: If SEC servers are unreachable after 3 retries.
        PermissionError: If data_dir is not writable.
    """

# alphaguard/ingestion/parser.py
def parse_filing(cik: str, filing: Any) -> ParsedFiling | None:
    """Parse a single XBRL/JSON filing into a ParsedFiling.

    Soft-fail: returns None and emits logging.warning on any XBRL
    taxonomy error, missing required field, or structural violation.
    Never raises — caller receives None on any parse error.
    """

def parse_universe(
    data_dir: Path,
    workers: int,
    lookback_years: int = 10,
) -> tuple[list[ParsedFiling], int]:
    """Parse all filings in the bulk archive using multiprocessing.

    The universe is discovered by enumerating all CIK directories present
    under `data_dir/submissions/` — no external ticker list is required.
    This guarantees survivorship-bias-free coverage (de-listed, acquired,
    and bankrupt companies are included as long as they appear in the
    SEC archive).

    Filings with `filing_date < (today - lookback_years)` are skipped.
    The cutoff is computed from `date.today()` at call time — re-running
    on a later date will widen the window, which is the intended behavior
    for the cron-scheduled VPS.

    Returns (successful_filings, failure_count).
    """

# alphaguard/ingestion/writer.py
def write_parquet(
    filings: list[ParsedFiling],
    output_dir: Path,
) -> list[Path]:
    """Write filings to Parquet, partitioned by year=YYYY/.

    Returns list of written file paths. Overwrites existing partitions
    for the same year (idempotent).

    Raises:
        OSError: If output_dir is not writable.
    """

# alphaguard/db/schema.py
def create_schema(conn: Client, db: str = "alphaguard") -> None:
    """Create database and filings table if they do not exist (idempotent)."""

# alphaguard/db/loader.py
def load_to_clickhouse(
    parquet_dir: Path,
    conn: Client,
    db: str = "alphaguard",
) -> LoadResult:
    """Load all Parquet files from parquet_dir into ClickHouse filings table.

    Idempotent: ReplacingMergeTree deduplicates on (ticker, filing_date, period_end).

    Raises:
        FileNotFoundError: If parquet_dir does not exist.
        clickhouse_driver.errors.Error: On ClickHouse connection failure.
    """

# alphaguard/pipeline/phase1.py
def run_phase1(config: Phase1Config) -> PipelineResult:
    """Execute full Phase 1 pipeline: sync → parse → write → load.

    Each stage logs progress. A failure in parse (soft) does not stop
    the pipeline. A failure in sync, write, or load raises immediately.
    """
```

### Error Cases

- **XBRL taxonomy mismatch** → `parse_filing` returns `None`, emits `logging.warning(f"[SKIP] cik={cik}: {reason}")`
- **SEC rate limit / connection failure** → `sync_bulk_edgar` retries 3× with exponential backoff, then raises `ConnectionError`
- **Missing required env var** → `load_phase1_config` raises `ValueError` with the missing var name
- **ClickHouse unreachable** → `load_to_clickhouse` raises `clickhouse_driver.errors.Error` immediately (no silent failure)

---

## CL Breakdown

### CL 1: Config + Data Models

**Files:**
- `pyproject.toml` (project metadata, pinned deps, ruff + mypy config)
- `.env.example` (template listing every env var read by `load_phase1_config`)
- `.gitignore` (must include `.env`, `*.parquet`, `data/`, `__pycache__/`)
- `alphaguard/__init__.py`
- `alphaguard/config.py`
- `alphaguard/models/__init__.py`
- `alphaguard/models/financials.py`
- `tests/__init__.py`
- `tests/test_models.py`

**What:** Define all Pydantic models (`FilingMetadata`, `IncomeStatement`, `BalanceSheet`, `CashFlowStatement`, `ParsedFiling`, `SyncResult`, `LoadResult`, `PipelineResult`) and `Phase1Config` with `load_phase1_config()`. Zero I/O — pure data contracts and env var loading. `pyproject.toml` pins `edgartools`, `pyarrow`, `lxml`, `clickhouse-driver`, `pydantic>=2`, `ruff`, `mypy`, `pytest`, `pytest-cov`.

**Tests:** `tests/test_models.py` — valid construction, `None` field defaults, type coercion, `load_phase1_config` raises on missing env vars.

**Review Gate:**
- ✅ All models instantiate with full and partial (None-field) data
- ✅ `load_phase1_config` raises `ValueError` when a required env var is absent
- ✅ `ruff check .` + `mypy --strict .` clean

---

### CL 2: Bulk Downloader

**Files:**
- `alphaguard/ingestion/__init__.py`
- `alphaguard/ingestion/downloader.py`
- `tests/test_downloader.py`

**What:** Implement `sync_bulk_edgar` using `edgartools` bulk download API. Support incremental sync via `since_date`. Implement 3× retry with exponential backoff on network errors.

**Tests:** `tests/test_downloader.py` — mock `edgartools` HTTP calls; assert incremental mode only fetches new entries; assert `ConnectionError` raised after 3 failures.

**Depends on:** CL 1 (`SyncResult` model)

**Review Gate:**
- ✅ `since_date=None` triggers full sync; `since_date` triggers incremental
- ✅ Network failure after 3 retries raises `ConnectionError`
- ✅ `sec_user_agent` is passed through to every HTTP request header

---

### CL 3: XBRL Parser + Parquet Writer

**Files:**
- `alphaguard/ingestion/parser.py`
- `alphaguard/ingestion/writer.py`
- `tests/test_parser.py`
- `tests/test_writer.py`

**What:** Implement `parse_filing` (soft-fail XBRL mapping to `ParsedFiling`) and `parse_universe` (multiprocessing pool over all CIKs in `data_dir`). Implement `write_parquet` that partitions output by `year=YYYY/`.

**Tests:**
- Fixtures live under `tests/fixtures/`, checked into the repo to keep CI hermetic (no SEC HTTP calls during testing):
  - `tests/fixtures/10k_sample.json` — stripped XBRL/JSON for one valid 10-K
  - `tests/fixtures/10k_custom_taxonomy.json` — filing with a non-standard tag, used to verify soft-fail
- `test_parser.py` — valid 10-K fixture parses correctly; non-standard taxonomy returns `None` + `logging.warning`; multiprocessing path runs with `workers=2`
- `test_writer.py` — written Parquet is readable via PyArrow; `year=` partition directories are created; re-run is idempotent

**Depends on:** CL 1 (`ParsedFiling` model)

**Review Gate:**
- ✅ Custom taxonomy tag that lacks standard mapping returns `None`, never raises
- ✅ `capex` stored as positive value regardless of sign in source filing
- ✅ Parquet output readable with `pyarrow.parquet.read_table`

---

### CL 4: ClickHouse Schema + Loader

**Files:**
- `alphaguard/db/__init__.py`
- `alphaguard/db/schema.py`
- `alphaguard/db/loader.py`
- `tests/test_loader.py`

**What:** Implement `create_schema` (idempotent DDL) and `load_to_clickhouse` (Parquet → ClickHouse insert). Use `ReplacingMergeTree` so re-running the loader deduplicates on `(ticker, filing_date, period_end)`.

**Tests:** `tests/test_loader.py` — use `clickhouse-local` (dependency-free, runs in CI without Docker) as the default test backend; Docker-hosted full server is a fallback for tests that need cluster behavior. Assert rows inserted match input count; assert re-run does not duplicate rows; assert PIT query `WHERE filing_date < '2020-01-01'` returns only pre-2020 filings.

**Depends on:** CL 1 (`LoadResult` model), CL 3 (Parquet files to load)

**Review Gate:**
- ✅ `create_schema` is idempotent (safe to call twice)
- ✅ Loading the same Parquet directory twice yields the same row count (dedup works)
- ✅ PIT slice query `WHERE filing_date < X` returns zero rows with `filing_date >= X`

---

### CL 5: Pipeline Orchestrator + CLI

**Files:**
- `alphaguard/pipeline/__init__.py`
- `alphaguard/pipeline/phase1.py`
- `tests/test_pipeline_phase1.py`

**What:** Implement `run_phase1` tying CL 1–4 into a single callable. Add `__main__` block for CLI invocation: `python -m alphaguard.pipeline.phase1`. Log stage progress and final `PipelineResult` summary.

**Logging:** Configure root logger in the `__main__` entrypoint with format `%(asctime)s %(levelname)s %(name)s: %(message)s`, level controlled by `LOG_LEVEL` env var (default `INFO`). Logs go to stdout only — no file sinks in Phase 1; the VPS cron wrapper redirects stdout/stderr to dated log files. Per-module loggers use `logging.getLogger(__name__)`.

**Tests:** `tests/test_pipeline_phase1.py` — end-to-end integration test using a small fixture dataset (5 CIKs, 2 years) against a local ClickHouse instance; assert `PipelineResult.load.rows_inserted > 0`; assert PIT slice works.

**Depends on:** CL 1–4

**Review Gate:**
- ✅ `python -m alphaguard.pipeline.phase1` exits 0 on success, non-zero on config error
- ✅ End-to-end integration test passes against a real ClickHouse instance
- ✅ `CL_LOG.md` created and all 5 CLs logged

---

## Data Model Diagram

```
ParsedFiling
  ├── metadata: FilingMetadata
  │     ├── cik, ticker, company_name, form_type
  │     ├── filing_date   ← PIT key (must be < trade_date in all queries)
  │     └── period_end    ← Fiscal period end
  ├── income_statement: IncomeStatement
  │     └── revenue, gross_profit, operating_income, net_income
  ├── balance_sheet: BalanceSheet
  │     └── total_assets, total_liabilities, total_equity, retained_earnings
  └── cash_flow: CashFlowStatement
        └── operating_cf, capex

ClickHouse: filings (wide table — one row = one ParsedFiling)
  ORDER BY (ticker, filing_date, period_end)
  PARTITION BY toYear(filing_date)
  ENGINE = ReplacingMergeTree(ingested_at)
```

---

## Integration Points

### With Phase 2 (Moat Factor Engine)

Phase 2 reads exclusively from the `filings` table via ClickHouse queries of the form:

```sql
SELECT ticker, filing_date, period_end,
       gross_profit / revenue          AS gross_margin,
       retained_earnings,
       capex / net_income              AS capex_to_ni
FROM alphaguard.filings
WHERE filing_date < {trade_date}
  AND form_type = '10-K'
ORDER BY ticker, filing_date DESC
```

PIT correctness is enforced at the **query layer**, not by data invariants. Phase 1's contract is narrower and concrete: every row's `filing_date` is exactly the SEC publication date for that filing (the date the filing first became public on EDGAR). Phase 2 is responsible for the `filing_date < trade_date` filter on every read. Phase 1 must never backfill, synthesize, or shift `filing_date` to anything other than the SEC-recorded publication date.

### With Ingestion VPS (Incremental Sync)

In production, the VPS runs `sync_bulk_edgar(since_date=max_filing_date_seen)` on a cron schedule, where `max_filing_date_seen` is the highest `filing_date` already present in the local ClickHouse `filings` table. The `since_date` parameter is the only coupling point between VPS scheduling and the ingestion module. Note that this is the filing publication date, **not** the cron's `last_run_date` — a filing published before the last run but indexed after will still be picked up on the next full weekly resync.

---

## Database Schema

```sql
CREATE DATABASE IF NOT EXISTS alphaguard;

CREATE TABLE IF NOT EXISTS alphaguard.filings (
    cik               String,
    ticker            LowCardinality(String),
    company_name      String,
    form_type         LowCardinality(String),
    filing_date       Date,
    period_end        Date,
    revenue           Nullable(Float64),
    gross_profit      Nullable(Float64),
    operating_income  Nullable(Float64),
    net_income        Nullable(Float64),
    total_assets      Nullable(Float64),
    total_liabilities Nullable(Float64),
    total_equity      Nullable(Float64),
    retained_earnings Nullable(Float64),
    operating_cf      Nullable(Float64),
    capex             Nullable(Float64),
    ingested_at       DateTime DEFAULT now()
)
ENGINE = ReplacingMergeTree(ingested_at)
PARTITION BY toYear(filing_date)
ORDER BY (ticker, filing_date, period_end);
```

**Key decisions:**
- `ReplacingMergeTree(ingested_at)` — deduplicates on sort key `(ticker, filing_date, period_end)`; most-recent `ingested_at` wins on re-ingest
- `PARTITION BY toYear(filing_date)` — enables fast partition pruning on date-range queries
- `LowCardinality(String)` on `ticker` and `form_type` — dictionary-encodes high-repetition columns for 2–4× compression

---

## Acceptance Criteria

- [ ] All 5 CLs merged and tests passing
- [ ] `ruff check .` + `mypy --strict .` clean
- [ ] >80% coverage on all new code
- [ ] `CL_LOG.md` created at repo root; all 5 CLs logged with description + merge date
- [ ] ClickHouse `filings` table queryable: PIT slice `WHERE filing_date < '2020-01-01'` returns only rows with `filing_date < '2020-01-01'` (sanity check that the filter works as a PIT primitive for Phase 2)
- [ ] Every row's `filing_date` matches the SEC-recorded publication date for that filing (verified by spot-checking ≥5 known 10-Ks against EDGAR's web UI)
- [ ] Re-running the full pipeline against the same source data produces identical row counts (idempotency verified)
- [ ] End-to-end integration test in CL 5 passes against a local ClickHouse instance

---

## Next Phase

→ **Phase 2: Moat Factor Engine & PIT Backtester**

Reads from `alphaguard.filings`, computes gross margin, retained earnings CAGR, CapEx/NI ratio, builds cross-sectional portfolio, and backtests against SPY under strict PIT conditions.

See `design/02-phase2-backtester.md` (to be created before Phase 2 implementation).

---

**Phase 1 Design Approved:** Quant Architecture Team — 2026-05-28
