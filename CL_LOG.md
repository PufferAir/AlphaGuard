# Changelist Log

Chronological record of every merged CL. Each entry: CL ID, date, title, scope summary, and link to design doc section.

---

## Phase 1 — SEC EDGAR Bulk Ingestion Pipeline

Design doc: [`design/01-phase1-ingestion.md`](design/01-phase1-ingestion.md) (Status: Approved, 2026-05-28)

### CL 1 — Config + Data Models

- **Date:** 2026-05-28
- **Scope:** Project scaffolding (`pyproject.toml`, `.env.example`, `.gitignore`), Pydantic data models (`FilingMetadata`, `IncomeStatement`, `BalanceSheet`, `CashFlowStatement`, `ParsedFiling`, `SyncResult`, `LoadResult`, `PipelineResult`), and `Phase1Config` + `load_phase1_config()`. Zero I/O.
- **Files:** `pyproject.toml`, `.env.example`, `.gitignore`, `alphaguard/__init__.py`, `alphaguard/config.py`, `alphaguard/models/__init__.py`, `alphaguard/models/financials.py`, `tests/__init__.py`, `tests/test_models.py`, `CL_LOG.md`
- **Tests:** 24/24 passing, 100% coverage on new code
- **Gates:** ✅ ruff ✅ mypy --strict ✅ pytest ≥80% coverage
- **Design doc reference:** § CL Breakdown — CL 1
