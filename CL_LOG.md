# Changelist Log

Chronological record of every merged CL. Each entry: CL ID, date, title, scope summary, and link to design doc section.

---

## Phase 1 — SEC EDGAR Bulk Ingestion Pipeline

### CL 5 — Pipeline Orchestrator + CLI

- **Date:** 2026-06-02
- **Scope:** `run_phase1()` tying sync → parse → write → load into a single callable with per-stage progress logging. `main()` entry point for `python -m alphaguard.pipeline.phase1`: loads config from env, runs the pipeline, prints `PipelineResult` as JSON to stdout, exits 0 on success / non-zero on config or runtime error. Logging configured via `LOG_LEVEL` env var (default `INFO`), stdout only. Three integration tests (skipped without local ClickHouse) validate E2E row insertion, PIT slice correctness, and idempotent re-run via `FINAL`.
- **Files:** `alphaguard/pipeline/__init__.py`, `alphaguard/pipeline/phase1.py`, `tests/test_pipeline_phase1.py`
- **Tests:** 19 new tests (16 unit + 3 integration, skipped without local ClickHouse); 98% coverage on `phase1.py`; 97% overall
- **Gates:** ✅ ruff ✅ mypy --strict ✅ pytest 97% overall coverage
- **Design doc reference:** § CL Breakdown — CL 5

---


Design doc: [`design/01-phase1-ingestion.md`](design/01-phase1-ingestion.md) (Status: Approved, 2026-05-28)

### CL 4 — ClickHouse Schema + Loader

- **Date:** 2026-06-02
- **Scope:** `create_schema()` (idempotent DDL for `alphaguard.filings` ReplacingMergeTree, partitioned by `toYear(filing_date)`, ordered by `(ticker, filing_date, period_end)`), `validate_db()` (regex guard against SQL-identifier injection in f-string interpolation), and `load_to_clickhouse()` (recursive Parquet → CH insert; narrow try/except around `pq.read_table` so ClickHouse-side errors propagate as `clickhouse_driver.errors.Error` per the design-doc contract; assumes `create_schema` ran first). Integration tests honor `CLICKHOUSE_HOST`/`CLICKHOUSE_PORT` env vars and are skipped when no server is reachable. Added mypy override for `clickhouse_driver`.
- **Files:** `alphaguard/db/__init__.py`, `alphaguard/db/schema.py`, `alphaguard/db/loader.py`, `tests/test_loader.py`, `pyproject.toml` (added clickhouse_driver mypy override)
- **Tests:** 21 new tests (17 unit + 4 integration, skipped without local ClickHouse); 100% coverage on `schema.py` and `loader.py`
- **Gates:** ✅ ruff ✅ mypy --strict ✅ pytest 100% coverage on new code
- **Design doc reference:** § CL Breakdown — CL 4

---

### CL 3 — XBRL Parser + Parquet Writer

- **Date:** 2026-06-02
- **Scope:** `parse_filing()` (soft-fail XBRL extraction via `Financials.extract()` + exact-match-preferred label-search fallback for gross_profit/retained_earnings), `_parse_cik_worker` (module-level multiprocessing worker), `_init_worker` (Pool initializer for one-time edgar storage setup), `_lookback_cutoff` (calendar-year arithmetic with Feb 29 clamp), `parse_universe()` (pool-based CIK enumeration with overflow-file filter and `workers>=1` guard), and `write_parquet()` (year-partitioned Parquet output). Added `_extract_from_statement()` private helper for DataFrame label search. Added mypy overrides for pandas/pyarrow. Added two fixture JSON files under `tests/fixtures/` and a `TestParseFilingFromFixture` class that loads them.
- **Files:** `alphaguard/ingestion/parser.py`, `alphaguard/ingestion/writer.py`, `tests/test_parser.py`, `tests/test_writer.py`, `tests/fixtures/10k_sample.json`, `tests/fixtures/10k_custom_taxonomy.json`, `pyproject.toml` (added pandas/pyarrow mypy overrides)
- **Tests:** 42/42 new tests passing (88/88 total), 94% coverage on `parser.py`, 100% on `writer.py`
- **Gates:** ✅ ruff ✅ mypy --strict ✅ pytest 97% overall coverage
- **Design doc reference:** § CL Breakdown — CL 3

---

### CL 2 — Bulk Downloader

- **Date:** 2026-05-28
- **Scope:** `sync_bulk_edgar()` wrapping edgartools bulk download with 3× exponential-backoff retry, `since_date` incremental filter (submissions-only re-download), and `SyncResult` population. Two private helpers: `_count_index_entries` (scans CIK JSON files, filters by filing publication date) and `_dir_size`.
- **Files:** `alphaguard/ingestion/__init__.py`, `alphaguard/ingestion/downloader.py`, `tests/test_downloader.py`, `pyproject.toml` (added mypy override for untyped `edgar` package)
- **Tests:** 14/14 passing, 96% coverage on `downloader.py`
- **Gates:** ✅ ruff ✅ mypy --strict ✅ pytest ≥80% coverage
- **Design doc reference:** § CL Breakdown — CL 2

---

### CL 1 — Config + Data Models

- **Date:** 2026-05-28
- **Scope:** Project scaffolding (`pyproject.toml`, `.env.example`, `.gitignore`), Pydantic data models (`FilingMetadata`, `IncomeStatement`, `BalanceSheet`, `CashFlowStatement`, `ParsedFiling`, `SyncResult`, `LoadResult`, `PipelineResult`), and `Phase1Config` + `load_phase1_config()`. Zero I/O.
- **Files:** `pyproject.toml`, `.env.example`, `.gitignore`, `alphaguard/__init__.py`, `alphaguard/config.py`, `alphaguard/models/__init__.py`, `alphaguard/models/financials.py`, `tests/__init__.py`, `tests/test_models.py`, `CL_LOG.md`
- **Tests:** 24/24 passing, 100% coverage on new code
- **Gates:** ✅ ruff ✅ mypy --strict ✅ pytest ≥80% coverage
- **Design doc reference:** § CL Breakdown — CL 1
