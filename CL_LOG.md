# Changelist Log

Chronological record of every merged CL. Each entry: CL ID, date, title, scope summary, and link to design doc section.

---

## Phase 1 — SEC EDGAR Bulk Ingestion Pipeline

Design doc: [`design/01-phase1-ingestion.md`](design/01-phase1-ingestion.md) (Status: Approved, 2026-05-28)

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
