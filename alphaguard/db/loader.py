import logging
from pathlib import Path

import pyarrow.parquet as pq
from clickhouse_driver import Client

from alphaguard.db.schema import validate_db
from alphaguard.models.financials import LoadResult

log = logging.getLogger(__name__)

_COLS: tuple[str, ...] = (
    "cik",
    "ticker",
    "company_name",
    "form_type",
    "filing_date",
    "period_end",
    "revenue",
    "gross_profit",
    "operating_income",
    "net_income",
    "total_assets",
    "total_liabilities",
    "total_equity",
    "retained_earnings",
    "operating_cf",
    "capex",
)


def load_to_clickhouse(
    parquet_dir: Path,
    conn: Client,
    db: str = "alphaguard",
) -> LoadResult:
    """Load all Parquet files from parquet_dir into ClickHouse filings table.

    Idempotent: ReplacingMergeTree deduplicates on (ticker, filing_date, period_end).

    Precondition: caller must have run ``create_schema(conn, db)`` so that the
    ``{db}.filings`` table exists.

    Failure modes:
        - A corrupt or unreadable Parquet file is logged + appended to
          ``LoadResult.errors`` and the loader continues with the next file.
        - A ClickHouse-side failure (connection drop, type mismatch, etc.)
          propagates out as ``clickhouse_driver.errors.Error`` — silent
          partial loads would mask data-loss bugs in downstream PIT queries.

    Raises:
        FileNotFoundError: If parquet_dir does not exist.
        clickhouse_driver.errors.Error: On any ClickHouse-side failure.
    """
    validate_db(db)
    if not parquet_dir.exists():
        raise FileNotFoundError(f"parquet_dir does not exist: {parquet_dir}")

    col_list = ",".join(_COLS)
    insert_q = f"INSERT INTO {db}.filings ({col_list}) VALUES"

    rows_inserted = 0
    errors: list[str] = []

    for path in sorted(parquet_dir.rglob("*.parquet")):
        try:
            table = pq.read_table(path)  # type: ignore[no-untyped-call]
            rows = table.to_pylist()
        except Exception as exc:
            log.warning("Failed to read %s: %s", path, exc)
            errors.append(f"{path}: {exc}")
            continue

        if not rows:
            continue
        n = conn.execute(insert_q, rows)
        rows_inserted += int(n or 0)
        log.info("Inserted %d rows from %s", int(n or 0), path)

    return LoadResult(rows_inserted=rows_inserted, rows_skipped=0, errors=errors)
