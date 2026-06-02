import json
import logging
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pandas as pd
import pytest

from alphaguard.ingestion.parser import (
    _extract_from_statement,
    _lookback_cutoff,
    _parse_cik_worker,
    parse_filing,
    parse_universe,
)
from alphaguard.models.financials import ParsedFiling

_MOD = "alphaguard.ingestion.parser"
_FIXTURES = Path(__file__).parent / "fixtures"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_stmt_mock(label: str, value: float) -> MagicMock:
    """Return a mock Statement whose to_dataframe() has one labelled row."""
    df = pd.DataFrame({"label": [label], "2022-12-31": [value]})
    stmt = MagicMock()
    stmt.to_dataframe.return_value = df
    return stmt


def _make_mock_financials(
    revenue: float = 1_000_000.0,
    gross_profit: float = 400_000.0,
    operating_income: float = 200_000.0,
    net_income: float = 150_000.0,
    total_assets: float = 5_000_000.0,
    total_liabilities: float = 2_000_000.0,
    total_equity: float = 3_000_000.0,
    retained_earnings: float = 1_200_000.0,
    operating_cf: float = 250_000.0,
    capex: float = -80_000.0,
) -> MagicMock:
    m = MagicMock()
    m.get_revenue.return_value = revenue
    m.get_operating_income.return_value = operating_income
    m.get_net_income.return_value = net_income
    m.get_total_assets.return_value = total_assets
    m.get_total_liabilities.return_value = total_liabilities
    m.get_stockholders_equity.return_value = total_equity
    m.get_operating_cash_flow.return_value = operating_cf
    m.get_capital_expenditures.return_value = capex
    m.income_statement.return_value = _make_stmt_mock("Gross Profit", gross_profit)
    m.balance_sheet.return_value = _make_stmt_mock(
        "Retained Earnings", retained_earnings
    )
    return m


def _make_mock_filing(
    cik: int = 1,
    company: str = "Test Corp",
    form: str = "10-K",
    filing_date: str = "2023-01-15",
    report_date: str = "2022-12-31",
) -> MagicMock:
    f = MagicMock()
    f.cik = cik
    f.company = company
    f.form = form
    f.filing_date = filing_date
    f.report_date = report_date
    return f


def _patch_parser(
    monkeypatch: pytest.MonkeyPatch,
    financials_mock: Any,
    ticker: str = "TEST",
) -> None:
    monkeypatch.setattr(f"{_MOD}.Financials.extract", lambda _f: financials_mock)
    monkeypatch.setattr(f"{_MOD}.find_ticker_safe", lambda _cik: ticker)


def _load_fixture_filing(fixture_path: Path) -> SimpleNamespace:
    """Construct a filing namespace from a fixture JSON in SEC submissions shape.

    Mirrors the attribute surface (.company, .form, .filing_date, .report_date)
    that `parse_filing` reads from edgartools' Filing object.
    """
    data = json.loads(fixture_path.read_text())
    recent = data["filings"]["recent"]
    return SimpleNamespace(
        cik=int(data["cik"]),
        company=data["name"],
        form=recent["form"][0],
        filing_date=recent["filingDate"][0],
        report_date=recent["reportDate"][0],
    )


# ---------------------------------------------------------------------------
# TestParseFiling
# ---------------------------------------------------------------------------

class TestParseFiling:
    def test_valid_filing_returns_parsed_filing(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fin = _make_mock_financials()
        _patch_parser(monkeypatch, fin)
        result = parse_filing("0000000001", _make_mock_filing())
        assert isinstance(result, ParsedFiling)
        assert result.metadata.ticker == "TEST"
        assert result.metadata.form_type == "10-K"
        assert result.metadata.filing_date == date(2023, 1, 15)
        assert result.metadata.period_end == date(2022, 12, 31)
        assert result.income_statement.revenue == 1_000_000.0
        assert result.income_statement.net_income == 150_000.0
        assert result.balance_sheet.total_assets == 5_000_000.0
        assert result.cash_flow.operating_cf == 250_000.0

    def test_gross_profit_extracted_from_statement(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fin = _make_mock_financials(gross_profit=400_000.0)
        _patch_parser(monkeypatch, fin)
        result = parse_filing("0000000001", _make_mock_filing())
        assert result is not None
        assert result.income_statement.gross_profit == 400_000.0

    def test_retained_earnings_extracted_from_statement(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fin = _make_mock_financials(retained_earnings=1_200_000.0)
        _patch_parser(monkeypatch, fin)
        result = parse_filing("0000000001", _make_mock_filing())
        assert result is not None
        assert result.balance_sheet.retained_earnings == 1_200_000.0

    def test_capex_stored_as_positive(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fin = _make_mock_financials(capex=-500_000.0)
        _patch_parser(monkeypatch, fin)
        result = parse_filing("0000000001", _make_mock_filing())
        assert result is not None
        assert result.cash_flow.capex == 500_000.0

    def test_capex_none_when_not_available(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fin = _make_mock_financials()
        fin.get_capital_expenditures.return_value = None
        _patch_parser(monkeypatch, fin)
        result = parse_filing("0000000001", _make_mock_filing())
        assert result is not None
        assert result.cash_flow.capex is None

    def test_none_financials_returns_none_and_warns(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        _patch_parser(monkeypatch, None)
        with caplog.at_level(logging.WARNING, logger="alphaguard.ingestion.parser"):
            result = parse_filing("0000000001", _make_mock_filing())
        assert result is None
        assert any("SKIP" in r.message for r in caplog.records)

    def test_exception_returns_none_and_warns(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        monkeypatch.setattr(
            f"{_MOD}.Financials.extract",
            lambda _f: (_ for _ in ()).throw(RuntimeError("bad taxonomy")),
        )
        monkeypatch.setattr(f"{_MOD}.find_ticker_safe", lambda _cik: "TEST")
        with caplog.at_level(logging.WARNING, logger="alphaguard.ingestion.parser"):
            result = parse_filing("0000000001", _make_mock_filing())
        assert result is None
        assert any("SKIP" in r.message for r in caplog.records)

    def test_metadata_fields_match_filing_attrs(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fin = _make_mock_financials()
        _patch_parser(monkeypatch, fin)
        filing = _make_mock_filing(
            company="Acme Inc",
            form="10-Q",
            filing_date="2022-08-05",
            report_date="2022-06-30",
        )
        result = parse_filing("9999", filing)
        assert result is not None
        assert result.metadata.company_name == "Acme Inc"
        assert result.metadata.form_type == "10-Q"
        assert result.metadata.filing_date == date(2022, 8, 5)
        assert result.metadata.period_end == date(2022, 6, 30)

    def test_empty_ticker_when_not_in_reference(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fin = _make_mock_financials()
        _patch_parser(monkeypatch, fin, ticker=None)  # type: ignore[arg-type]
        result = parse_filing("0000000001", _make_mock_filing())
        assert result is not None
        assert result.metadata.ticker == ""


# ---------------------------------------------------------------------------
# TestParseFilingFromFixture — exercises the on-disk JSON fixtures so they
# are not dead files (design doc CL 3 mandates hermetic CI via these).
# ---------------------------------------------------------------------------

class TestParseFilingFromFixture:
    def test_valid_10k_fixture_parses(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fin = _make_mock_financials()
        _patch_parser(monkeypatch, fin)
        filing = _load_fixture_filing(_FIXTURES / "10k_sample.json")
        result = parse_filing("0000000001", filing)
        assert result is not None
        assert result.metadata.form_type == "10-K"
        assert result.metadata.filing_date == date(2023, 1, 15)
        assert result.metadata.period_end == date(2022, 12, 31)

    def test_custom_taxonomy_fixture_soft_fails(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        # Custom-taxonomy filing: Financials.extract finds no standard mapping.
        monkeypatch.setattr(f"{_MOD}.Financials.extract", lambda _f: None)
        monkeypatch.setattr(f"{_MOD}.find_ticker_safe", lambda _cik: None)
        filing = _load_fixture_filing(_FIXTURES / "10k_custom_taxonomy.json")
        with caplog.at_level(logging.WARNING, logger="alphaguard.ingestion.parser"):
            result = parse_filing("0000000002", filing)
        assert result is None
        assert any("SKIP" in r.message for r in caplog.records)


# ---------------------------------------------------------------------------
# TestParseUniverse
# ---------------------------------------------------------------------------

def _make_cik_json(base_dir: Path, cik: str) -> None:
    submissions_dir = base_dir / "submissions"
    submissions_dir.mkdir(parents=True, exist_ok=True)
    (submissions_dir / f"CIK{cik}.json").write_text(json.dumps({}))


def _make_cik_overflow_json(base_dir: Path, cik: str, n: int) -> None:
    """Mimic EDGAR's overflow submission files for large filers."""
    submissions_dir = base_dir / "submissions"
    submissions_dir.mkdir(parents=True, exist_ok=True)
    name = f"CIK{cik}-submissions-{n:03d}.json"
    (submissions_dir / name).write_text(json.dumps({}))


class _FakePool:
    """Drop-in test double for multiprocessing.Pool."""

    def __init__(self, *a: object, **kw: object) -> None:
        pass

    def map(self, fn: Any, args: Any) -> list[Any]:
        return [fn(a) for a in args]

    def __enter__(self) -> "_FakePool":
        return self

    def __exit__(self, *a: object) -> None:
        pass


class TestParseUniverse:
    def test_empty_submissions_dir_returns_empty(self, tmp_path: Path) -> None:
        (tmp_path / "submissions").mkdir()
        filings, failures = parse_universe(tmp_path, workers=1)
        assert filings == []
        assert failures == 0

    def test_missing_submissions_dir_returns_empty(self, tmp_path: Path) -> None:
        filings, failures = parse_universe(tmp_path, workers=1)
        assert filings == []
        assert failures == 0

    def test_runs_with_workers_2(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _make_cik_json(tmp_path, "0000000001")
        _make_cik_json(tmp_path, "0000000002")

        def _fake_worker(
            args: tuple[str, int],
        ) -> tuple[list[ParsedFiling], int]:
            return [], 0

        monkeypatch.setattr(f"{_MOD}._parse_cik_worker", _fake_worker)
        import multiprocessing

        monkeypatch.setattr(multiprocessing, "Pool", _FakePool)
        filings, failures = parse_universe(tmp_path, workers=2)
        assert filings == []
        assert failures == 0

    def test_aggregates_failure_count(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _make_cik_json(tmp_path, "0000000001")

        def _fake_worker(
            args: tuple[str, int],
        ) -> tuple[list[ParsedFiling], int]:
            return [], 3

        monkeypatch.setattr(f"{_MOD}._parse_cik_worker", _fake_worker)

        import multiprocessing

        monkeypatch.setattr(multiprocessing, "Pool", _FakePool)
        _, failures = parse_universe(tmp_path, workers=1)
        assert failures == 3

    def test_overflow_submission_files_are_excluded(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """Overflow files like CIK0000320193-submissions-001.json must not
        be enumerated as separate CIKs — they would crash int(cik) and
        inflate the failure count for every large filer."""
        _make_cik_json(tmp_path, "0000320193")
        _make_cik_overflow_json(tmp_path, "0000320193", 1)
        _make_cik_overflow_json(tmp_path, "0000320193", 2)

        seen: list[str] = []

        def _fake_worker(
            args: tuple[str, int],
        ) -> tuple[list[ParsedFiling], int]:
            seen.append(args[0])
            return [], 0

        monkeypatch.setattr(f"{_MOD}._parse_cik_worker", _fake_worker)
        import multiprocessing

        monkeypatch.setattr(multiprocessing, "Pool", _FakePool)
        parse_universe(tmp_path, workers=1)
        assert seen == ["0000320193"]

    def test_workers_zero_does_not_crash(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        """multiprocessing.Pool(0) raises ValueError — guard must coerce up."""
        _make_cik_json(tmp_path, "0000000001")

        def _fake_worker(
            args: tuple[str, int],
        ) -> tuple[list[ParsedFiling], int]:
            return [], 0

        monkeypatch.setattr(f"{_MOD}._parse_cik_worker", _fake_worker)
        import multiprocessing

        monkeypatch.setattr(multiprocessing, "Pool", _FakePool)
        filings, failures = parse_universe(tmp_path, workers=0)
        assert filings == []
        assert failures == 0


# ---------------------------------------------------------------------------
# TestLookbackCutoff
# ---------------------------------------------------------------------------

class TestLookbackCutoff:
    def test_non_leap_year_arithmetic(self) -> None:
        assert _lookback_cutoff(date(2026, 6, 2), 10) == date(2016, 6, 2)

    def test_feb_29_clamps_to_feb_28(self) -> None:
        # 2020 was a leap year; 2010 was not.
        assert _lookback_cutoff(date(2020, 2, 29), 10) == date(2010, 2, 28)

    def test_calendar_year_not_365_day_drift(self) -> None:
        # Naive 10*365 arithmetic would produce 2016-06-04 vs the correct 2016-06-02
        # (2–3 day drift from accumulated leap days). Verify we use calendar years.
        cutoff = _lookback_cutoff(date(2026, 6, 2), 10)
        assert cutoff.year == 2016
        assert cutoff.month == 6
        assert cutoff.day == 2


# ---------------------------------------------------------------------------
# TestExtractFromStatement (private helper coverage)
# ---------------------------------------------------------------------------

class TestExtractFromStatement:
    def test_returns_none_for_none_stmt(self) -> None:
        assert _extract_from_statement(None, [r"Gross Profit"]) is None

    def test_returns_none_for_empty_dataframe(self) -> None:
        stmt = MagicMock()
        stmt.to_dataframe.return_value = pd.DataFrame()
        assert _extract_from_statement(stmt, [r"Gross Profit"]) is None

    def test_returns_none_when_no_period_columns(self) -> None:
        stmt = MagicMock()
        df = pd.DataFrame(
            {"label": ["Gross Profit"], "concept": ["us-gaap:GrossProfit"]}
        )
        stmt.to_dataframe.return_value = df
        assert _extract_from_statement(stmt, [r"Gross Profit"]) is None

    def test_returns_none_when_label_column_missing(self) -> None:
        stmt = MagicMock()
        df = pd.DataFrame({"concept": ["x"], "2022-12-31": [100.0]})
        stmt.to_dataframe.return_value = df
        assert _extract_from_statement(stmt, [r"Gross Profit"]) is None

    def test_returns_none_when_no_label_matches(self) -> None:
        stmt = MagicMock()
        df = pd.DataFrame({"label": ["Operating Income"], "2022-12-31": [100.0]})
        stmt.to_dataframe.return_value = df
        assert _extract_from_statement(stmt, [r"Gross Profit"]) is None

    def test_skips_nan_value_and_returns_none(self) -> None:
        stmt = MagicMock()
        df = pd.DataFrame({"label": ["Gross Profit"], "2022-12-31": [float("nan")]})
        stmt.to_dataframe.return_value = df
        assert _extract_from_statement(stmt, [r"Gross Profit"]) is None

    def test_returns_none_on_to_dataframe_exception(self) -> None:
        stmt = MagicMock()
        stmt.to_dataframe.side_effect = RuntimeError("parse failure")
        assert _extract_from_statement(stmt, [r"Gross Profit"]) is None

    def test_returns_float_for_matching_label(self) -> None:
        stmt = MagicMock()
        df = pd.DataFrame({"label": ["Gross Profit"], "2022-12-31": [400_000.0]})
        stmt.to_dataframe.return_value = df
        result = _extract_from_statement(stmt, [r"Gross Profit"])
        assert result == 400_000.0

    def test_falls_through_to_second_pattern(self) -> None:
        stmt = MagicMock()
        df = pd.DataFrame(
            {"label": ["Gross Margin", "Revenue"], "2022-12-31": [350_000.0, 900_000.0]}
        )
        stmt.to_dataframe.return_value = df
        result = _extract_from_statement(stmt, [r"Gross Profit", r"Gross Margin"])
        assert result == 350_000.0

    def test_exact_match_preferred_over_substring(self) -> None:
        """A subtotal/percentage row whose label contains the keyword must not
        shadow an exact-match row that appears later in the statement."""
        stmt = MagicMock()
        df = pd.DataFrame(
            {
                "label": ["Gross Profit Margin %", "Gross Profit"],
                "2022-12-31": [0.42, 400_000.0],
            }
        )
        stmt.to_dataframe.return_value = df
        assert _extract_from_statement(stmt, [r"Gross Profit"]) == 400_000.0

    def test_substring_fallback_when_no_exact_match(self) -> None:
        stmt = MagicMock()
        df = pd.DataFrame(
            {"label": ["Total Retained Earnings"], "2022-12-31": [1_000.0]}
        )
        stmt.to_dataframe.return_value = df
        assert _extract_from_statement(stmt, [r"Retained Earnings"]) == 1_000.0


# ---------------------------------------------------------------------------
# TestParseCikWorker (direct worker coverage)
# ---------------------------------------------------------------------------

class TestParseCikWorker:
    def test_returns_empty_on_company_error(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            f"{_MOD}.edgar.Company",
            lambda _cik: (_ for _ in ()).throw(RuntimeError("no company")),
        )
        results, failures = _parse_cik_worker(("0000000001", 10))
        assert results == []
        assert failures == 1

    def test_skips_filings_before_lookback_cutoff(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        old_filing = MagicMock()
        old_filing.filing_date = "2000-01-01"

        company_mock = MagicMock()
        company_mock.get_filings.return_value = [old_filing]

        monkeypatch.setattr(f"{_MOD}.edgar.Company", lambda _cik: company_mock)

        results, failures = _parse_cik_worker(("0000000001", 10))
        assert results == []
        assert failures == 0

    def test_counts_parse_failure(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        recent_filing = MagicMock()
        recent_filing.filing_date = "2023-01-15"

        company_mock = MagicMock()
        company_mock.get_filings.return_value = [recent_filing]

        monkeypatch.setattr(f"{_MOD}.edgar.Company", lambda _cik: company_mock)
        monkeypatch.setattr(f"{_MOD}.Financials.extract", lambda _f: None)
        monkeypatch.setattr(f"{_MOD}.find_ticker_safe", lambda _cik: "TEST")

        results, failures = _parse_cik_worker(("0000000001", 10))
        assert results == []
        assert failures == 1

    def test_returns_successful_filings(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        recent_filing = MagicMock()
        recent_filing.filing_date = "2023-01-15"
        recent_filing.report_date = "2022-12-31"
        recent_filing.company = "Test Corp"
        recent_filing.form = "10-K"

        company_mock = MagicMock()
        company_mock.get_filings.return_value = [recent_filing]

        fin = _make_mock_financials()
        monkeypatch.setattr(f"{_MOD}.edgar.Company", lambda _cik: company_mock)
        monkeypatch.setattr(f"{_MOD}.Financials.extract", lambda _f: fin)
        monkeypatch.setattr(f"{_MOD}.find_ticker_safe", lambda _cik: "TEST")

        results, failures = _parse_cik_worker(("0000000001", 10))
        assert len(results) == 1
        assert failures == 0
        assert isinstance(results[0], ParsedFiling)
