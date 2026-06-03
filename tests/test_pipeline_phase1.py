"""Tests for alphaguard.pipeline.phase1 — orchestrator + CLI."""
from __future__ import annotations

import datetime
import json
import os
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from clickhouse_driver import Client

from alphaguard.config import Phase1Config
from alphaguard.db.schema import create_schema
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
from alphaguard.pipeline.phase1 import main, run_phase1

# ---------------------------------------------------------------------------
# Shared constants
# ---------------------------------------------------------------------------

_PATCH = "alphaguard.pipeline.phase1"

_SYNC_RESULT = SyncResult(
    archive_bytes_downloaded=500_000,
    index_entries_added=10,
    errors=[],
)

_LOAD_RESULT = LoadResult(rows_inserted=10, rows_skipped=0, errors=[])

_GOOD_ENV = {
    "EDGAR_DATA_DIR": "/tmp/edgar",
    "PARQUET_OUTPUT_DIR": "/tmp/parquet",
    "CLICKHOUSE_HOST": "localhost",
    "SEC_USER_AGENT": "AlphaGuard/1.0 test@example.com",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_filing(
    ticker: str,
    filing_date: datetime.date,
    period_end: datetime.date,
) -> ParsedFiling:
    return ParsedFiling(
        metadata=FilingMetadata(
            cik="0000000001",
            ticker=ticker,
            company_name=f"{ticker} Corp",
            form_type="10-K",
            filing_date=filing_date,
            period_end=period_end,
        ),
        income_statement=IncomeStatement(
            revenue=1_000_000.0,
            gross_profit=400_000.0,
            operating_income=200_000.0,
            net_income=150_000.0,
        ),
        balance_sheet=BalanceSheet(
            total_assets=5_000_000.0,
            total_liabilities=2_000_000.0,
            total_equity=3_000_000.0,
            retained_earnings=500_000.0,
        ),
        cash_flow=CashFlowStatement(operating_cf=180_000.0, capex=50_000.0),
    )


def _five_cik_two_year_filings() -> list[ParsedFiling]:
    """10 synthetic filings: 5 tickers × 2 fiscal years."""
    tickers = ["AALF", "BBBT", "CCCU", "DDDV", "EEEW"]
    filings: list[ParsedFiling] = []
    for ticker in tickers:
        for year in (2022, 2023):
            filings.append(
                _make_filing(
                    ticker=ticker,
                    filing_date=datetime.date(year, 3, 31),
                    period_end=datetime.date(year - 1, 12, 31),
                )
            )
    return filings


def _make_config(
    tmp_path: Path,
    ch_host: str = "localhost",
    ch_port: int = 9000,
    ch_db: str = "alphaguard",
) -> Phase1Config:
    return Phase1Config(
        edgar_data_dir=tmp_path / "edgar",
        parquet_output_dir=tmp_path / "parquet",
        clickhouse_host=ch_host,
        clickhouse_port=ch_port,
        clickhouse_db=ch_db,
        sec_user_agent="AlphaGuard/1.0 test@example.com",
        workers=1,
        lookback_years=10,
    )


# ---------------------------------------------------------------------------
# ClickHouse availability gate (integration tests only)
# ---------------------------------------------------------------------------

_CH_HOST = os.environ.get("CLICKHOUSE_HOST", "localhost")
_CH_PORT = int(os.environ.get("CLICKHOUSE_PORT", "9000"))


def _ch_available() -> bool:
    try:
        Client(_CH_HOST, port=_CH_PORT).execute("SELECT 1")
        return True
    except Exception:
        return False


requires_ch = pytest.mark.skipif(
    not _ch_available(), reason=f"ClickHouse not running on {_CH_HOST}:{_CH_PORT}"
)


# ---------------------------------------------------------------------------
# TestRunPhase1 — unit tests, all external deps mocked
# ---------------------------------------------------------------------------


class TestRunPhase1:
    def test_returns_pipeline_result(self, tmp_path: Path) -> None:
        cfg = _make_config(tmp_path)
        with (
            patch(f"{_PATCH}.sync_bulk_edgar", return_value=_SYNC_RESULT),
            patch(f"{_PATCH}.parse_universe", return_value=([], 0)),
            patch(f"{_PATCH}.write_parquet", return_value=[]),
            patch(f"{_PATCH}.create_schema"),
            patch(f"{_PATCH}.load_to_clickhouse", return_value=_LOAD_RESULT),
            patch(f"{_PATCH}.Client", return_value=MagicMock()),
        ):
            result = run_phase1(cfg)
        assert isinstance(result, PipelineResult)

    def test_sync_called_with_data_dir_and_agent(self, tmp_path: Path) -> None:
        cfg = _make_config(tmp_path)
        with (
            patch(f"{_PATCH}.sync_bulk_edgar", return_value=_SYNC_RESULT) as m,
            patch(f"{_PATCH}.parse_universe", return_value=([], 0)),
            patch(f"{_PATCH}.write_parquet", return_value=[]),
            patch(f"{_PATCH}.create_schema"),
            patch(f"{_PATCH}.load_to_clickhouse", return_value=_LOAD_RESULT),
            patch(f"{_PATCH}.Client", return_value=MagicMock()),
        ):
            run_phase1(cfg)
        m.assert_called_once_with(cfg.edgar_data_dir, cfg.sec_user_agent)

    def test_parse_called_with_data_dir_workers_lookback(self, tmp_path: Path) -> None:
        cfg = _make_config(tmp_path)
        with (
            patch(f"{_PATCH}.sync_bulk_edgar", return_value=_SYNC_RESULT),
            patch(f"{_PATCH}.parse_universe", return_value=([], 0)) as m,
            patch(f"{_PATCH}.write_parquet", return_value=[]),
            patch(f"{_PATCH}.create_schema"),
            patch(f"{_PATCH}.load_to_clickhouse", return_value=_LOAD_RESULT),
            patch(f"{_PATCH}.Client", return_value=MagicMock()),
        ):
            run_phase1(cfg)
        m.assert_called_once_with(cfg.edgar_data_dir, cfg.workers, cfg.lookback_years)

    def test_write_called_with_filings_and_output_dir(self, tmp_path: Path) -> None:
        filings = _five_cik_two_year_filings()
        cfg = _make_config(tmp_path)
        with (
            patch(f"{_PATCH}.sync_bulk_edgar", return_value=_SYNC_RESULT),
            patch(f"{_PATCH}.parse_universe", return_value=(filings, 0)),
            patch(f"{_PATCH}.write_parquet", return_value=[]) as m,
            patch(f"{_PATCH}.create_schema"),
            patch(f"{_PATCH}.load_to_clickhouse", return_value=_LOAD_RESULT),
            patch(f"{_PATCH}.Client", return_value=MagicMock()),
        ):
            run_phase1(cfg)
        m.assert_called_once_with(filings, cfg.parquet_output_dir)

    def test_schema_created_before_load(self, tmp_path: Path) -> None:
        call_order: list[str] = []

        def record_schema(*args: object, **kwargs: object) -> None:
            call_order.append("schema")

        def record_load(*args: object, **kwargs: object) -> LoadResult:
            call_order.append("load")
            return _LOAD_RESULT

        cfg = _make_config(tmp_path)
        with (
            patch(f"{_PATCH}.sync_bulk_edgar", return_value=_SYNC_RESULT),
            patch(f"{_PATCH}.parse_universe", return_value=([], 0)),
            patch(f"{_PATCH}.write_parquet", return_value=[]),
            patch(f"{_PATCH}.create_schema", side_effect=record_schema),
            patch(f"{_PATCH}.load_to_clickhouse", side_effect=record_load),
            patch(f"{_PATCH}.Client", return_value=MagicMock()),
        ):
            run_phase1(cfg)
        assert call_order == ["schema", "load"]

    def test_load_called_with_parquet_dir_conn_and_db(self, tmp_path: Path) -> None:
        mock_conn = MagicMock()
        cfg = _make_config(tmp_path, ch_db="mydb")
        with (
            patch(f"{_PATCH}.sync_bulk_edgar", return_value=_SYNC_RESULT),
            patch(f"{_PATCH}.parse_universe", return_value=([], 0)),
            patch(f"{_PATCH}.write_parquet", return_value=[]),
            patch(f"{_PATCH}.create_schema"),
            patch(f"{_PATCH}.load_to_clickhouse", return_value=_LOAD_RESULT) as m,
            patch(f"{_PATCH}.Client", return_value=mock_conn),
        ):
            run_phase1(cfg)
        m.assert_called_once_with(cfg.parquet_output_dir, mock_conn, "mydb")

    def test_client_created_with_host_and_port(self, tmp_path: Path) -> None:
        cfg = _make_config(tmp_path, ch_host="ch-server", ch_port=9001)
        with (
            patch(f"{_PATCH}.sync_bulk_edgar", return_value=_SYNC_RESULT),
            patch(f"{_PATCH}.parse_universe", return_value=([], 0)),
            patch(f"{_PATCH}.write_parquet", return_value=[]),
            patch(f"{_PATCH}.create_schema"),
            patch(f"{_PATCH}.load_to_clickhouse", return_value=_LOAD_RESULT),
            patch(f"{_PATCH}.Client") as m_cls,
        ):
            m_cls.return_value = MagicMock()
            run_phase1(cfg)
        m_cls.assert_called_once_with("ch-server", port=9001)

    def test_result_parsed_count_reflects_filings(self, tmp_path: Path) -> None:
        filings = _five_cik_two_year_filings()
        cfg = _make_config(tmp_path)
        with (
            patch(f"{_PATCH}.sync_bulk_edgar", return_value=_SYNC_RESULT),
            patch(f"{_PATCH}.parse_universe", return_value=(filings, 0)),
            patch(f"{_PATCH}.write_parquet", return_value=[]),
            patch(f"{_PATCH}.create_schema"),
            patch(f"{_PATCH}.load_to_clickhouse", return_value=_LOAD_RESULT),
            patch(f"{_PATCH}.Client", return_value=MagicMock()),
        ):
            result = run_phase1(cfg)
        assert result.parsed == 10

    def test_result_parse_failures_propagated(self, tmp_path: Path) -> None:
        cfg = _make_config(tmp_path)
        with (
            patch(f"{_PATCH}.sync_bulk_edgar", return_value=_SYNC_RESULT),
            patch(f"{_PATCH}.parse_universe", return_value=([], 7)),
            patch(f"{_PATCH}.write_parquet", return_value=[]),
            patch(f"{_PATCH}.create_schema"),
            patch(f"{_PATCH}.load_to_clickhouse", return_value=_LOAD_RESULT),
            patch(f"{_PATCH}.Client", return_value=MagicMock()),
        ):
            result = run_phase1(cfg)
        assert result.parse_failures == 7

    def test_result_sync_equals_sync_result(self, tmp_path: Path) -> None:
        cfg = _make_config(tmp_path)
        with (
            patch(f"{_PATCH}.sync_bulk_edgar", return_value=_SYNC_RESULT),
            patch(f"{_PATCH}.parse_universe", return_value=([], 0)),
            patch(f"{_PATCH}.write_parquet", return_value=[]),
            patch(f"{_PATCH}.create_schema"),
            patch(f"{_PATCH}.load_to_clickhouse", return_value=_LOAD_RESULT),
            patch(f"{_PATCH}.Client", return_value=MagicMock()),
        ):
            result = run_phase1(cfg)
        assert result.sync == _SYNC_RESULT

    def test_sync_failure_propagates(self, tmp_path: Path) -> None:
        cfg = _make_config(tmp_path)
        with (
            patch(f"{_PATCH}.sync_bulk_edgar", side_effect=ConnectionError("SEC down")),
            patch(f"{_PATCH}.parse_universe", return_value=([], 0)),
            patch(f"{_PATCH}.write_parquet", return_value=[]),
            patch(f"{_PATCH}.create_schema"),
            patch(f"{_PATCH}.load_to_clickhouse", return_value=_LOAD_RESULT),
            patch(f"{_PATCH}.Client", return_value=MagicMock()),
        ):
            with pytest.raises(ConnectionError, match="SEC down"):
                run_phase1(cfg)

    def test_write_failure_propagates(self, tmp_path: Path) -> None:
        cfg = _make_config(tmp_path)
        with (
            patch(f"{_PATCH}.sync_bulk_edgar", return_value=_SYNC_RESULT),
            patch(f"{_PATCH}.parse_universe", return_value=([], 0)),
            patch(f"{_PATCH}.write_parquet", side_effect=OSError("disk full")),
            patch(f"{_PATCH}.create_schema"),
            patch(f"{_PATCH}.load_to_clickhouse", return_value=_LOAD_RESULT),
            patch(f"{_PATCH}.Client", return_value=MagicMock()),
        ):
            with pytest.raises(OSError, match="disk full"):
                run_phase1(cfg)


# ---------------------------------------------------------------------------
# TestPhase1CLI — main() with mocked deps
# ---------------------------------------------------------------------------

_FULL_RESULT = PipelineResult(
    sync=_SYNC_RESULT,
    parsed=10,
    parse_failures=0,
    load=_LOAD_RESULT,
)


class TestPhase1CLI:
    def test_exits_nonzero_on_missing_env(self) -> None:
        bad_env = {k: v for k, v in _GOOD_ENV.items() if k != "SEC_USER_AGENT"}
        with patch.dict("os.environ", bad_env, clear=True):
            with pytest.raises(SystemExit) as exc_info:
                main()
        assert exc_info.value.code != 0

    def test_exits_zero_on_success(self, capsys: pytest.CaptureFixture[str]) -> None:
        with (
            patch.dict("os.environ", _GOOD_ENV, clear=True),
            patch(f"{_PATCH}.run_phase1", return_value=_FULL_RESULT),
        ):
            with pytest.raises(SystemExit) as exc_info:
                main()
        assert exc_info.value.code == 0

    def test_prints_json_on_success(self, capsys: pytest.CaptureFixture[str]) -> None:
        with (
            patch.dict("os.environ", _GOOD_ENV, clear=True),
            patch(f"{_PATCH}.run_phase1", return_value=_FULL_RESULT),
        ):
            with pytest.raises(SystemExit):
                main()
        out = capsys.readouterr().out
        data = json.loads(out)
        assert data["parsed"] == 10
        assert data["parse_failures"] == 0
        assert data["sync"]["index_entries_added"] == 10

    def test_exits_nonzero_on_pipeline_failure(self) -> None:
        with (
            patch.dict("os.environ", _GOOD_ENV, clear=True),
            patch(f"{_PATCH}.run_phase1", side_effect=ConnectionError("SEC down")),
        ):
            with pytest.raises(SystemExit) as exc_info:
                main()
        assert exc_info.value.code != 0


# ---------------------------------------------------------------------------
# TestPhase1Integration — requires a live ClickHouse instance
# ---------------------------------------------------------------------------

_TEST_DB = "alphaguard_test_cl5"


@requires_ch
class TestPhase1Integration:
    @pytest.fixture()
    def ch_conn(self) -> Iterator[Client]:
        conn = Client(_CH_HOST, port=_CH_PORT)
        conn.execute(f"DROP DATABASE IF EXISTS {_TEST_DB}")
        create_schema(conn, db=_TEST_DB)
        yield conn
        conn.execute(f"DROP DATABASE IF EXISTS {_TEST_DB}")

    def test_e2e_rows_inserted(self, ch_conn: Client, tmp_path: Path) -> None:
        filings = _five_cik_two_year_filings()
        cfg = _make_config(tmp_path, ch_host=_CH_HOST, ch_port=_CH_PORT, ch_db=_TEST_DB)
        with (
            patch(f"{_PATCH}.sync_bulk_edgar", return_value=_SYNC_RESULT),
            patch(f"{_PATCH}.parse_universe", return_value=(filings, 0)),
            patch(f"{_PATCH}.Client", return_value=ch_conn),
        ):
            result = run_phase1(cfg)
        assert result.parsed == 10
        assert result.parse_failures == 0
        assert result.load.rows_inserted == 10

    def test_pit_slice_returns_only_pre_cutoff_rows(
        self, ch_conn: Client, tmp_path: Path
    ) -> None:
        pre_2023 = [
            _make_filing(
                ticker=f"P{i}",
                filing_date=datetime.date(2022, 6, i + 1),
                period_end=datetime.date(2021, 12, 31),
            )
            for i in range(3)
        ]
        post_2023 = [
            _make_filing(
                ticker=f"Q{i}",
                filing_date=datetime.date(2023, 6, i + 1),
                period_end=datetime.date(2022, 12, 31),
            )
            for i in range(4)
        ]
        cfg = _make_config(tmp_path, ch_host=_CH_HOST, ch_port=_CH_PORT, ch_db=_TEST_DB)
        with (
            patch(f"{_PATCH}.sync_bulk_edgar", return_value=_SYNC_RESULT),
            patch(f"{_PATCH}.parse_universe", return_value=(pre_2023 + post_2023, 0)),
            patch(f"{_PATCH}.Client", return_value=ch_conn),
        ):
            run_phase1(cfg)
        rows = ch_conn.execute(
            f"SELECT count() FROM {_TEST_DB}.filings WHERE filing_date < '2023-01-01'"
        )
        assert rows[0][0] == 3

    def test_idempotent_rerun_yields_same_row_count(
        self, ch_conn: Client, tmp_path: Path
    ) -> None:
        filings = _five_cik_two_year_filings()
        cfg = _make_config(tmp_path, ch_host=_CH_HOST, ch_port=_CH_PORT, ch_db=_TEST_DB)
        with (
            patch(f"{_PATCH}.sync_bulk_edgar", return_value=_SYNC_RESULT),
            patch(f"{_PATCH}.parse_universe", return_value=(filings, 0)),
            patch(f"{_PATCH}.Client", return_value=ch_conn),
        ):
            run_phase1(cfg)
            run_phase1(cfg)
        rows = ch_conn.execute(f"SELECT count() FROM {_TEST_DB}.filings FINAL")
        assert rows[0][0] == 10
