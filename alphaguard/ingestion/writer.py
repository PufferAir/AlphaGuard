import logging
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from alphaguard.models.financials import ParsedFiling

log = logging.getLogger(__name__)

_PARQUET_SCHEMA = pa.schema(
    [
        pa.field("cik", pa.string()),
        pa.field("ticker", pa.string()),
        pa.field("company_name", pa.string()),
        pa.field("form_type", pa.string()),
        pa.field("filing_date", pa.date32()),
        pa.field("period_end", pa.date32()),
        pa.field("revenue", pa.float64()),
        pa.field("gross_profit", pa.float64()),
        pa.field("operating_income", pa.float64()),
        pa.field("net_income", pa.float64()),
        pa.field("total_assets", pa.float64()),
        pa.field("total_liabilities", pa.float64()),
        pa.field("total_equity", pa.float64()),
        pa.field("retained_earnings", pa.float64()),
        pa.field("operating_cf", pa.float64()),
        pa.field("capex", pa.float64()),
    ]
)


def _filing_to_row(f: ParsedFiling) -> dict[str, object]:
    m = f.metadata
    i = f.income_statement
    b = f.balance_sheet
    c = f.cash_flow
    return {
        "cik": m.cik,
        "ticker": m.ticker,
        "company_name": m.company_name,
        "form_type": m.form_type,
        "filing_date": m.filing_date,
        "period_end": m.period_end,
        "revenue": i.revenue,
        "gross_profit": i.gross_profit,
        "operating_income": i.operating_income,
        "net_income": i.net_income,
        "total_assets": b.total_assets,
        "total_liabilities": b.total_liabilities,
        "total_equity": b.total_equity,
        "retained_earnings": b.retained_earnings,
        "operating_cf": c.operating_cf,
        "capex": c.capex,
    }


def write_parquet(
    filings: list[ParsedFiling],
    output_dir: Path,
) -> list[Path]:
    """Write filings to Parquet, partitioned by year=YYYY/.

    Returns list of written file paths. Overwrites existing partitions
    for the same year (idempotent).

    Raises:
        OSError: If output_dir is not writable.
    """
    output_dir.mkdir(parents=True, exist_ok=True)

    by_year: dict[int, list[dict[str, object]]] = {}
    for filing in filings:
        year = filing.metadata.filing_date.year
        by_year.setdefault(year, []).append(_filing_to_row(filing))

    written: list[Path] = []
    for year, rows in sorted(by_year.items()):
        year_dir = output_dir / f"year={year}"
        year_dir.mkdir(parents=True, exist_ok=True)
        table = pa.Table.from_pylist(rows, schema=_PARQUET_SCHEMA)
        out_path = year_dir / "filings.parquet"
        pq.write_table(table, out_path)  # type: ignore[no-untyped-call]
        log.info("Wrote %d rows to %s", len(rows), out_path)
        written.append(out_path)

    return written
