from datetime import date
from pathlib import Path
from unittest.mock import patch

import pyarrow.parquet as pq
import pytest

from alphaguard.ingestion.writer import write_parquet
from alphaguard.models.financials import (
    BalanceSheet,
    CashFlowStatement,
    FilingMetadata,
    IncomeStatement,
    ParsedFiling,
)


def _make_filing(
    ticker: str = "TEST",
    filing_date: date = date(2023, 1, 15),
    period_end: date = date(2022, 12, 31),
) -> ParsedFiling:
    return ParsedFiling(
        metadata=FilingMetadata(
            cik="0000000001",
            ticker=ticker,
            company_name="Test Corp",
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
            retained_earnings=1_200_000.0,
        ),
        cash_flow=CashFlowStatement(
            operating_cf=250_000.0,
            capex=80_000.0,
        ),
    )


def _make_filings_multi_year() -> list[ParsedFiling]:
    return [
        _make_filing(filing_date=date(2023, 1, 15)),
        _make_filing(filing_date=date(2023, 7, 20)),
        _make_filing(filing_date=date(2022, 2, 10), period_end=date(2021, 12, 31)),
    ]


class TestWriteParquet:
    def test_written_parquet_readable_with_pyarrow(self, tmp_path: Path) -> None:
        filings = _make_filings_multi_year()
        write_parquet(filings, tmp_path)
        table_2023 = pq.read_table(tmp_path / "year=2023" / "filings.parquet")  # type: ignore[no-untyped-call]
        assert len(table_2023) == 2
        table_2022 = pq.read_table(tmp_path / "year=2022" / "filings.parquet")  # type: ignore[no-untyped-call]
        assert len(table_2022) == 1

    def test_year_partition_directories_created(self, tmp_path: Path) -> None:
        write_parquet(_make_filings_multi_year(), tmp_path)
        assert (tmp_path / "year=2023").is_dir()
        assert (tmp_path / "year=2022").is_dir()

    def test_rerun_is_idempotent(self, tmp_path: Path) -> None:
        filings = _make_filings_multi_year()
        write_parquet(filings, tmp_path)
        write_parquet(filings, tmp_path)
        table = pq.read_table(tmp_path / "year=2023" / "filings.parquet")  # type: ignore[no-untyped-call]
        assert len(table) == 2

    def test_returns_written_paths(self, tmp_path: Path) -> None:
        paths = write_parquet(_make_filings_multi_year(), tmp_path)
        assert len(paths) == 2
        assert all(isinstance(p, Path) for p in paths)
        assert all(p.name == "filings.parquet" for p in paths)
        assert {p.parent.name for p in paths} == {"year=2022", "year=2023"}

    def test_empty_list_returns_no_paths(self, tmp_path: Path) -> None:
        paths = write_parquet([], tmp_path)
        assert paths == []

    def test_none_fields_written_as_null(self, tmp_path: Path) -> None:
        filing = _make_filing()
        filing.income_statement.revenue = None
        filing.cash_flow.capex = None
        write_parquet([filing], tmp_path)
        table = pq.read_table(tmp_path / "year=2023" / "filings.parquet")  # type: ignore[no-untyped-call]
        revenue_col = table.column("revenue")
        assert revenue_col[0].is_valid is False
        capex_col = table.column("capex")
        assert capex_col[0].is_valid is False

    def test_raises_on_unwritable_dir(self, tmp_path: Path) -> None:
        with patch(
            "alphaguard.ingestion.writer.Path.mkdir",
            side_effect=OSError("read-only"),
        ):
            with pytest.raises(OSError):
                write_parquet(_make_filings_multi_year(), tmp_path / "locked")
