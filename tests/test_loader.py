from __future__ import annotations

import datetime
import os
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from clickhouse_driver import Client
from clickhouse_driver.errors import NetworkError

from alphaguard.db.loader import _COLS, load_to_clickhouse
from alphaguard.db.schema import create_schema, validate_db
from alphaguard.ingestion.writer import write_parquet
from alphaguard.models.financials import (
    BalanceSheet,
    CashFlowStatement,
    FilingMetadata,
    IncomeStatement,
    ParsedFiling,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_filing(
    ticker: str = "AAPL",
    filing_date: datetime.date = datetime.date(2022, 3, 1),
    period_end: datetime.date = datetime.date(2021, 12, 31),
) -> ParsedFiling:
    return ParsedFiling(
        metadata=FilingMetadata(
            cik="0000320193",
            ticker=ticker,
            company_name="Apple Inc.",
            form_type="10-K",
            filing_date=filing_date,
            period_end=period_end,
        ),
        income_statement=IncomeStatement(
            revenue=365_817_000_000.0,
            gross_profit=152_836_000_000.0,
            operating_income=108_949_000_000.0,
            net_income=94_680_000_000.0,
        ),
        balance_sheet=BalanceSheet(
            total_assets=351_002_000_000.0,
            total_liabilities=287_912_000_000.0,
            total_equity=63_090_000_000.0,
            retained_earnings=5_562_000_000.0,
        ),
        cash_flow=CashFlowStatement(
            operating_cf=104_038_000_000.0,
            capex=11_085_000_000.0,
        ),
    )


def _make_parquet(tmp_path: Path, filings: list[ParsedFiling]) -> Path:
    """Write filings to a parquet dir and return the dir path."""
    write_parquet(filings, tmp_path)
    return tmp_path


# ---------------------------------------------------------------------------
# Availability check for integration tests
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
# TestCreateSchema
# ---------------------------------------------------------------------------


class TestCreateSchema:
    def test_execute_called_twice(self) -> None:
        conn = MagicMock()
        create_schema(conn)
        assert conn.execute.call_count == 2

    def test_first_call_creates_database(self) -> None:
        conn = MagicMock()
        create_schema(conn, db="testdb")
        sql: str = conn.execute.call_args_list[0][0][0]
        assert "CREATE DATABASE IF NOT EXISTS" in sql
        assert "testdb" in sql

    def test_second_call_creates_table(self) -> None:
        conn = MagicMock()
        create_schema(conn, db="testdb")
        sql: str = conn.execute.call_args_list[1][0][0]
        assert "CREATE TABLE IF NOT EXISTS" in sql
        assert "filings" in sql
        assert "testdb" in sql

    def test_idempotent_second_call(self) -> None:
        conn = MagicMock()
        create_schema(conn)
        create_schema(conn)
        assert conn.execute.call_count == 4

    def test_raises_on_invalid_db_name(self) -> None:
        conn = MagicMock()
        with pytest.raises(ValueError, match="Invalid ClickHouse identifier"):
            create_schema(conn, db="bad-db")

    def test_validate_db_accepts_bare_identifier(self) -> None:
        validate_db("alphaguard")
        validate_db("Test_DB_123")

    def test_validate_db_rejects_dash(self) -> None:
        with pytest.raises(ValueError, match="Invalid ClickHouse identifier"):
            validate_db("a-b")

    def test_validate_db_rejects_leading_digit(self) -> None:
        with pytest.raises(ValueError, match="Invalid ClickHouse identifier"):
            validate_db("9db")


# ---------------------------------------------------------------------------
# TestLoadToClickhouse
# ---------------------------------------------------------------------------


class TestLoadToClickhouse:
    def test_raises_if_parquet_dir_missing(self, tmp_path: Path) -> None:
        conn = MagicMock()
        missing = tmp_path / "nonexistent"
        with pytest.raises(FileNotFoundError):
            load_to_clickhouse(missing, conn)

    def test_raises_on_invalid_db_name(self, tmp_path: Path) -> None:
        conn = MagicMock()
        with pytest.raises(ValueError, match="Invalid ClickHouse identifier"):
            load_to_clickhouse(tmp_path, conn, db="123bad")

    def test_empty_dir_returns_zero_rows(self, tmp_path: Path) -> None:
        conn = MagicMock()
        result = load_to_clickhouse(tmp_path, conn)
        assert result.rows_inserted == 0
        assert result.rows_skipped == 0
        assert result.errors == []

    def test_rows_inserted_from_execute(self, tmp_path: Path) -> None:
        conn = MagicMock()
        conn.execute.return_value = 3
        _make_parquet(tmp_path, [_make_filing() for _ in range(3)])
        result = load_to_clickhouse(tmp_path, conn)
        assert result.rows_inserted == 3

    def test_multiple_files_sums_rows(self, tmp_path: Path) -> None:
        conn = MagicMock()
        conn.execute.side_effect = [3, 2]
        dir_a = tmp_path / "a"
        dir_b = tmp_path / "b"
        dir_a.mkdir()
        dir_b.mkdir()
        _make_parquet(
            dir_a,
            [
                _make_filing(
                    ticker="AAA",
                    filing_date=datetime.date(2022, 3, 1),
                )
                for _ in range(3)
            ],
        )
        _make_parquet(
            dir_b,
            [
                _make_filing(
                    ticker="BBB",
                    filing_date=datetime.date(2021, 3, 1),
                )
                for _ in range(2)
            ],
        )
        # Combine both parquet dirs under tmp_path/combined
        import shutil

        combined = tmp_path / "combined"
        combined.mkdir()
        for src in sorted(tmp_path.rglob("*.parquet")):
            rel = src.relative_to(tmp_path)
            dest = combined / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(src, dest)

        conn2 = MagicMock()
        conn2.execute.side_effect = [3, 2]
        result = load_to_clickhouse(combined, conn2)
        assert result.rows_inserted == 5

    def test_rows_skipped_zero_on_success(self, tmp_path: Path) -> None:
        conn = MagicMock()
        conn.execute.return_value = 1
        _make_parquet(tmp_path, [_make_filing()])
        result = load_to_clickhouse(tmp_path, conn)
        assert result.rows_skipped == 0

    def test_clickhouse_error_propagates(self, tmp_path: Path) -> None:
        conn = MagicMock()
        conn.execute.side_effect = NetworkError("connection refused")
        _make_parquet(tmp_path, [_make_filing()])
        with pytest.raises(NetworkError):
            load_to_clickhouse(tmp_path, conn)

    def test_errors_empty_on_success(self, tmp_path: Path) -> None:
        conn = MagicMock()
        conn.execute.return_value = 1
        _make_parquet(tmp_path, [_make_filing()])
        result = load_to_clickhouse(tmp_path, conn)
        assert result.errors == []

    def test_corrupt_file_appends_error(self, tmp_path: Path) -> None:
        conn = MagicMock()
        bad_file = tmp_path / "year=2022" / "filings.parquet"
        bad_file.parent.mkdir(parents=True)
        bad_file.write_bytes(b"not a parquet file")
        result = load_to_clickhouse(tmp_path, conn)
        assert len(result.errors) == 1
        assert conn.execute.call_count == 0

    def test_corrupt_file_continues_next_file(self, tmp_path: Path) -> None:
        conn = MagicMock()
        conn.execute.return_value = 3
        # Write corrupt file for 2020, valid for 2021
        bad = tmp_path / "year=2020" / "filings.parquet"
        bad.parent.mkdir(parents=True)
        bad.write_bytes(b"garbage")
        _make_parquet(
            tmp_path,
            [
                _make_filing(
                    ticker="AAPL",
                    filing_date=datetime.date(2021, 3, 1),
                )
                for _ in range(3)
            ],
        )
        result = load_to_clickhouse(tmp_path, conn)
        assert result.rows_inserted == 3
        assert len(result.errors) == 1

    def test_empty_parquet_skips_execute(self, tmp_path: Path) -> None:
        conn = MagicMock()
        # write_parquet with empty list creates no files; create an empty one manually
        import pyarrow as pa
        import pyarrow.parquet as pq

        year_dir = tmp_path / "year=2022"
        year_dir.mkdir()
        empty_table = pa.table({"cik": pa.array([], type=pa.string())})
        pq.write_table(empty_table, year_dir / "filings.parquet")  # type: ignore[no-untyped-call]
        load_to_clickhouse(tmp_path, conn)
        conn.execute.assert_not_called()

    def test_insert_query_excludes_ingested_at(self, tmp_path: Path) -> None:
        conn = MagicMock()
        conn.execute.return_value = 1
        _make_parquet(tmp_path, [_make_filing()])
        load_to_clickhouse(tmp_path, conn)
        insert_sql: str = conn.execute.call_args[0][0]
        assert "ingested_at" not in insert_sql

    def test_insert_query_contains_all_cols(self, tmp_path: Path) -> None:
        conn = MagicMock()
        conn.execute.return_value = 1
        _make_parquet(tmp_path, [_make_filing()])
        load_to_clickhouse(tmp_path, conn)
        insert_sql: str = conn.execute.call_args[0][0]
        for col in _COLS:
            assert col in insert_sql


# ---------------------------------------------------------------------------
# TestClickHouseIntegration  (skipped unless ClickHouse is running)
# ---------------------------------------------------------------------------

_TEST_DB = "alphaguard_test_cl4"


@requires_ch
class TestClickHouseIntegration:
    @pytest.fixture()
    def ch_conn(self) -> Iterator[Client]:
        conn = Client(_CH_HOST, port=_CH_PORT)
        conn.execute(f"DROP DATABASE IF EXISTS {_TEST_DB}")
        create_schema(conn, db=_TEST_DB)
        yield conn
        conn.execute(f"DROP DATABASE IF EXISTS {_TEST_DB}")

    def test_create_schema_idempotent(self, ch_conn: Client) -> None:
        create_schema(ch_conn, db=_TEST_DB)  # second call must not raise

    def test_load_rows_inserted_matches_input(
        self, ch_conn: Client, tmp_path: Path
    ) -> None:
        filings = [
            _make_filing(
                ticker=f"T{i:02d}",
                filing_date=datetime.date(2022, 1, i + 1),
                period_end=datetime.date(2021, 12, 31),
            )
            for i in range(5)
        ]
        _make_parquet(tmp_path, filings)
        result = load_to_clickhouse(tmp_path, ch_conn, db=_TEST_DB)
        assert result.rows_inserted == 5
        assert result.errors == []

    def test_reload_same_dir_dedup(self, ch_conn: Client, tmp_path: Path) -> None:
        # Same (ticker, filing_date, period_end) triple on both loads → the
        # second insert collides with the first on the ReplacingMergeTree
        # sort key, so `... FINAL` collapses back to the original 5 rows.
        filings = [
            _make_filing(
                ticker=f"T{i:02d}",
                filing_date=datetime.date(2022, 1, i + 1),
                period_end=datetime.date(2021, 12, 31),
            )
            for i in range(5)
        ]
        _make_parquet(tmp_path, filings)
        load_to_clickhouse(tmp_path, ch_conn, db=_TEST_DB)
        load_to_clickhouse(tmp_path, ch_conn, db=_TEST_DB)
        rows = ch_conn.execute(f"SELECT count() FROM {_TEST_DB}.filings FINAL")
        assert rows[0][0] == 5

    def test_pit_filter(self, ch_conn: Client, tmp_path: Path) -> None:
        pre_2020 = [
            _make_filing(
                ticker=f"P{i}",
                filing_date=datetime.date(2019, 6, i + 1),
                period_end=datetime.date(2018, 12, 31),
            )
            for i in range(3)
        ]
        post_2020 = [
            _make_filing(
                ticker=f"Q{i}",
                filing_date=datetime.date(2021, 6, i + 1),
                period_end=datetime.date(2020, 12, 31),
            )
            for i in range(4)
        ]
        _make_parquet(tmp_path, pre_2020 + post_2020)
        load_to_clickhouse(tmp_path, ch_conn, db=_TEST_DB)
        rows = ch_conn.execute(
            f"SELECT count() FROM {_TEST_DB}.filings "
            f"WHERE filing_date < '2020-01-01'"
        )
        assert rows[0][0] == 3
