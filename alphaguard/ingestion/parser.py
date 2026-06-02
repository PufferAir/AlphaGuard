import logging
import multiprocessing
from datetime import date
from pathlib import Path
from typing import Any

import edgar
import pandas as pd
from edgar.financials import Financials
from edgar.reference.tickers import find_ticker_safe

from alphaguard.models.financials import (
    BalanceSheet,
    CashFlowStatement,
    FilingMetadata,
    IncomeStatement,
    ParsedFiling,
)

log = logging.getLogger(__name__)

_STMT_META_COLS = frozenset(
    {"concept", "label", "level", "abstract", "dimension", "is_breakdown"}
)


def _lookback_cutoff(today: date, lookback_years: int) -> date:
    """Shift `today` back by `lookback_years` calendar years.

    Handles Feb 29 by clamping to Feb 28 in non-leap target years.
    """
    year = today.year - lookback_years
    try:
        return today.replace(year=year)
    except ValueError:
        return today.replace(year=year, day=28)


def _extract_from_statement(stmt: Any, label_patterns: list[str]) -> float | None:
    """Search a Statement DataFrame for a value by label pattern.

    Prefers an exact (case-insensitive) label match over a substring match
    so that subtotal/percentage rows (e.g. "Gross Profit Margin %") do not
    shadow the target line. Uses the first (most-recent) period column.
    Returns None on any failure.
    """
    if stmt is None:
        return None
    try:
        df = stmt.to_dataframe()
        if df is None or df.empty or "label" not in df.columns:
            return None
        period_cols = [c for c in df.columns if c not in _STMT_META_COLS]
        if not period_cols:
            return None
        period_col = period_cols[0]
        labels = df["label"]
        for pattern in label_patterns:
            exact = df[labels.str.fullmatch(pattern, case=False, na=False)]
            candidates = (
                exact
                if not exact.empty
                else df[labels.str.contains(pattern, case=False, na=False)]
            )
            for val in candidates[period_col]:
                try:
                    if pd.isna(val) or val == "":
                        continue
                    return float(val)
                except (TypeError, ValueError):
                    continue
    except Exception as exc:
        log.debug("_extract_from_statement skipped: %s", exc)
    return None


def parse_filing(cik: str, filing: Any) -> ParsedFiling | None:
    """Parse a single XBRL/JSON filing into a ParsedFiling.

    Soft-fail: returns None and emits logging.warning on any XBRL
    taxonomy error, missing required field, or structural violation.
    Never raises — caller receives None on any parse error.
    """
    try:
        financials = Financials.extract(filing)
        if financials is None:
            log.warning("[SKIP] cik=%s: no XBRL data", cik)
            return None

        cap_raw = financials.get_capital_expenditures()
        capex = abs(cap_raw) if cap_raw is not None else None

        metadata = FilingMetadata(
            cik=str(cik),
            ticker=find_ticker_safe(int(cik)) or "",
            company_name=str(filing.company),
            form_type=str(filing.form),
            filing_date=date.fromisoformat(str(filing.filing_date)),
            period_end=date.fromisoformat(str(filing.report_date)),
        )
        income = IncomeStatement(
            revenue=financials.get_revenue(),
            gross_profit=_extract_from_statement(
                financials.income_statement(), [r"Gross Profit", r"Gross Margin"]
            ),
            operating_income=financials.get_operating_income(),
            net_income=financials.get_net_income(),
        )
        balance = BalanceSheet(
            total_assets=financials.get_total_assets(),
            total_liabilities=financials.get_total_liabilities(),
            total_equity=financials.get_stockholders_equity(),
            retained_earnings=_extract_from_statement(
                financials.balance_sheet(),
                [r"Retained Earnings", r"Accumulated Deficit"],
            ),
        )
        cash_flow = CashFlowStatement(
            operating_cf=financials.get_operating_cash_flow(),
            capex=capex,
        )
        return ParsedFiling(
            metadata=metadata,
            income_statement=income,
            balance_sheet=balance,
            cash_flow=cash_flow,
        )
    except Exception as exc:
        log.warning("[SKIP] cik=%s: %s", cik, exc)
        return None


def _init_worker(data_dir: Path) -> None:
    """Pool initializer — set edgar local storage once per worker process."""
    edgar.set_local_storage_path(data_dir)


def _parse_cik_worker(
    args: tuple[str, int],
) -> tuple[list[ParsedFiling], int]:
    """Module-level worker for multiprocessing pool. Top-level for pickling."""
    cik, lookback_years = args
    cutoff = _lookback_cutoff(date.today(), lookback_years)
    results: list[ParsedFiling] = []
    failures = 0
    try:
        company = edgar.Company(int(cik))
        filings = company.get_filings(form=["10-K", "10-Q"])
        for filing in filings:
            try:
                if date.fromisoformat(str(filing.filing_date)) < cutoff:
                    continue
            except (ValueError, TypeError):
                failures += 1
                continue
            parsed = parse_filing(cik, filing)
            if parsed is None:
                failures += 1
            else:
                results.append(parsed)
    except Exception as exc:
        log.warning("[SKIP] cik=%s: worker error: %s", cik, exc)
        failures += 1
    return results, failures


def parse_universe(
    data_dir: Path,
    workers: int,
    lookback_years: int = 10,
) -> tuple[list[ParsedFiling], int]:
    """Parse all filings in the bulk archive using multiprocessing.

    The universe is discovered by enumerating all CIK directories present
    under data_dir/submissions/ — no external ticker list is required.
    Overflow submission files (e.g. CIK0000320193-submissions-001.json)
    are filtered out so the same CIK is not enumerated twice.

    Returns (successful_filings, failure_count).
    """
    submissions_dir = data_dir / "submissions"
    ciks = [
        cik
        for f in submissions_dir.glob("CIK*.json")
        if (cik := f.stem.replace("CIK", "")).isdigit()
    ]
    if not ciks:
        return [], 0

    workers = max(1, workers)
    args_list = [(cik, lookback_years) for cik in ciks]
    with multiprocessing.Pool(
        workers, initializer=_init_worker, initargs=(data_dir,)
    ) as pool:
        batch = pool.map(_parse_cik_worker, args_list)

    all_filings = [f for results, _ in batch for f in results]
    total_failures = sum(n for _, n in batch)
    return all_filings, total_failures
