import os
from datetime import date
from pathlib import Path

import pytest

from alphaguard.config import Phase1Config, load_phase1_config
from alphaguard.models.financials import (
    BalanceSheet,
    CashFlowStatement,
    FilingMetadata,
    IncomeStatement,
    LoadResult,
    ParsedFiling,
    PipelineResult,
    SyncResult,
)

_REQUIRED_ENV = {
    "EDGAR_DATA_DIR": "/tmp/edgar",
    "PARQUET_OUTPUT_DIR": "/tmp/parquet",
    "CLICKHOUSE_HOST": "localhost",
    "SEC_USER_AGENT": "AlphaGuard/1.0 test@example.com",
}

_SAMPLE_METADATA = dict(
    cik="0000012345",
    ticker="AAPL",
    company_name="Apple Inc.",
    form_type="10-K",
    filing_date=date(2023, 1, 3),
    period_end=date(2022, 12, 31),
)


class TestFilingMetadata:
    def test_valid_construction(self) -> None:
        m = FilingMetadata(**_SAMPLE_METADATA)
        assert m.cik == "0000012345"
        assert m.ticker == "AAPL"
        assert m.filing_date == date(2023, 1, 3)
        assert m.period_end == date(2022, 12, 31)
        assert m.form_type == "10-K"


class TestIncomeStatement:
    def test_all_none_by_default(self) -> None:
        s = IncomeStatement()
        assert s.revenue is None
        assert s.gross_profit is None
        assert s.operating_income is None
        assert s.net_income is None

    def test_full_construction(self) -> None:
        s = IncomeStatement(
            revenue=1e9, gross_profit=4e8, operating_income=2e8, net_income=1e8
        )
        assert s.revenue == 1e9
        assert s.net_income == 1e8

    def test_partial_construction(self) -> None:
        s = IncomeStatement(revenue=5e8)
        assert s.revenue == 5e8
        assert s.gross_profit is None


class TestBalanceSheet:
    def test_all_none_by_default(self) -> None:
        b = BalanceSheet()
        assert b.total_assets is None
        assert b.total_liabilities is None
        assert b.total_equity is None
        assert b.retained_earnings is None

    def test_full_construction(self) -> None:
        b = BalanceSheet(
            total_assets=2e9,
            total_liabilities=8e8,
            total_equity=1.2e9,
            retained_earnings=6e8,
        )
        assert b.total_assets == 2e9
        assert b.retained_earnings == 6e8


class TestCashFlowStatement:
    def test_all_none_by_default(self) -> None:
        c = CashFlowStatement()
        assert c.operating_cf is None
        assert c.capex is None

    def test_capex_stored_as_positive(self) -> None:
        c = CashFlowStatement(operating_cf=5e8, capex=1e8)
        assert c.capex == 1e8  # positive convention per design doc


class TestParsedFiling:
    def test_nested_composition(self) -> None:
        pf = ParsedFiling(
            metadata=FilingMetadata(**_SAMPLE_METADATA),
            income_statement=IncomeStatement(revenue=1e9),
            balance_sheet=BalanceSheet(),
            cash_flow=CashFlowStatement(),
        )
        assert pf.metadata.ticker == "AAPL"
        assert pf.income_statement.revenue == 1e9
        assert pf.balance_sheet.total_assets is None
        assert pf.cash_flow.capex is None

    def test_all_submodels_empty(self) -> None:
        pf = ParsedFiling(
            metadata=FilingMetadata(**_SAMPLE_METADATA),
            income_statement=IncomeStatement(),
            balance_sheet=BalanceSheet(),
            cash_flow=CashFlowStatement(),
        )
        assert pf.income_statement.net_income is None


class TestSyncResult:
    def test_construction(self) -> None:
        r = SyncResult(archive_bytes_downloaded=1024, index_entries_added=5, errors=[])
        assert r.archive_bytes_downloaded == 1024
        assert r.index_entries_added == 5
        assert r.errors == []

    def test_with_errors(self) -> None:
        r = SyncResult(
            archive_bytes_downloaded=0, index_entries_added=0, errors=["timeout"]
        )
        assert r.errors == ["timeout"]


class TestLoadResult:
    def test_construction(self) -> None:
        r = LoadResult(rows_inserted=100, rows_skipped=2, errors=[])
        assert r.rows_inserted == 100
        assert r.rows_skipped == 2


class TestPipelineResult:
    def test_construction(self) -> None:
        r = PipelineResult(
            sync=SyncResult(
                archive_bytes_downloaded=0, index_entries_added=0, errors=[]
            ),
            parsed=50,
            parse_failures=2,
            load=LoadResult(rows_inserted=48, rows_skipped=0, errors=[]),
        )
        assert r.parsed == 50
        assert r.parse_failures == 2
        assert r.load.rows_inserted == 48


class TestPhase1Config:
    def test_path_coercion_from_string(self) -> None:
        cfg = Phase1Config(
            edgar_data_dir="/tmp/edgar",
            parquet_output_dir="/tmp/parquet",
            clickhouse_host="localhost",
            clickhouse_port=9000,
            clickhouse_db="alphaguard",
            sec_user_agent="AlphaGuard/1.0 test@example.com",
            workers=4,
        )
        assert isinstance(cfg.edgar_data_dir, Path)
        assert isinstance(cfg.parquet_output_dir, Path)

    def test_lookback_years_default(self) -> None:
        cfg = Phase1Config(
            edgar_data_dir="/tmp/edgar",
            parquet_output_dir="/tmp/parquet",
            clickhouse_host="localhost",
            clickhouse_port=9000,
            clickhouse_db="alphaguard",
            sec_user_agent="AlphaGuard/1.0 test@example.com",
            workers=4,
        )
        assert cfg.lookback_years == 10


class TestLoadPhase1Config:
    def test_raises_on_all_missing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        for var in _REQUIRED_ENV:
            monkeypatch.delenv(var, raising=False)
        with pytest.raises(ValueError, match="Missing required env vars"):
            load_phase1_config()

    def test_error_message_lists_missing_vars(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        for var in _REQUIRED_ENV:
            monkeypatch.delenv(var, raising=False)
        with pytest.raises(ValueError) as exc_info:
            load_phase1_config()
        msg = str(exc_info.value)
        assert "EDGAR_DATA_DIR" in msg
        assert "SEC_USER_AGENT" in msg

    def test_raises_on_partial_missing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        for var, val in _REQUIRED_ENV.items():
            monkeypatch.setenv(var, val)
        monkeypatch.delenv("CLICKHOUSE_HOST", raising=False)
        with pytest.raises(ValueError, match="CLICKHOUSE_HOST"):
            load_phase1_config()

    def test_success_with_required_only(self, monkeypatch: pytest.MonkeyPatch) -> None:
        for var, val in _REQUIRED_ENV.items():
            monkeypatch.setenv(var, val)
        monkeypatch.delenv("CLICKHOUSE_PORT", raising=False)
        monkeypatch.delenv("CLICKHOUSE_DB", raising=False)
        monkeypatch.delenv("PARSE_WORKERS", raising=False)
        cfg = load_phase1_config()
        assert cfg.clickhouse_host == "localhost"
        assert cfg.clickhouse_port == 9000
        assert cfg.clickhouse_db == "alphaguard"
        assert cfg.lookback_years == 10

    def test_workers_defaults_to_cpu_count(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        for var, val in _REQUIRED_ENV.items():
            monkeypatch.setenv(var, val)
        monkeypatch.delenv("PARSE_WORKERS", raising=False)
        cfg = load_phase1_config()
        assert cfg.workers == (os.cpu_count() or 4)

    def test_workers_from_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        for var, val in _REQUIRED_ENV.items():
            monkeypatch.setenv(var, val)
        monkeypatch.setenv("PARSE_WORKERS", "8")
        cfg = load_phase1_config()
        assert cfg.workers == 8

    def test_custom_port_and_db(self, monkeypatch: pytest.MonkeyPatch) -> None:
        for var, val in _REQUIRED_ENV.items():
            monkeypatch.setenv(var, val)
        monkeypatch.setenv("CLICKHOUSE_PORT", "8123")
        monkeypatch.setenv("CLICKHOUSE_DB", "mydb")
        cfg = load_phase1_config()
        assert cfg.clickhouse_port == 8123
        assert cfg.clickhouse_db == "mydb"

    def test_edgar_data_dir_is_path(self, monkeypatch: pytest.MonkeyPatch) -> None:
        for var, val in _REQUIRED_ENV.items():
            monkeypatch.setenv(var, val)
        cfg = load_phase1_config()
        assert isinstance(cfg.edgar_data_dir, Path)
        assert cfg.edgar_data_dir == Path("/tmp/edgar")
