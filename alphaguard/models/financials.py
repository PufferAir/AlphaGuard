from datetime import date

from pydantic import BaseModel


class FilingMetadata(BaseModel):
    cik: str
    ticker: str
    company_name: str
    form_type: str  # "10-K" or "10-Q"
    filing_date: date  # SEC publication date — the PIT key
    period_end: date  # Fiscal period end date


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
    capex: float | None = None  # Stored as positive value (absolute magnitude)


class ParsedFiling(BaseModel):
    metadata: FilingMetadata
    income_statement: IncomeStatement
    balance_sheet: BalanceSheet
    cash_flow: CashFlowStatement


class SyncResult(BaseModel):
    # Bulk sync operates on the EDGAR archive, not per-filing.
    # `archive_bytes_downloaded` is total bytes pulled from SEC this run.
    # `index_entries_added` is the count of new submission index rows after sync.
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
