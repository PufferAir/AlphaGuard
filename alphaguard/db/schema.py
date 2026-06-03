import logging
import re

from clickhouse_driver import Client

log = logging.getLogger(__name__)
_VALID_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def validate_db(db: str) -> None:
    """Reject anything that is not a bare SQL identifier.

    Used to guard f-string interpolation of `db` into DDL/DML, since
    clickhouse-driver does not parameterize identifiers.
    """
    if not _VALID_IDENT.fullmatch(db):
        raise ValueError(f"Invalid ClickHouse identifier: {db!r}")


def create_schema(conn: Client, db: str = "alphaguard") -> None:
    """Create database and filings table if they do not exist (idempotent)."""
    validate_db(db)
    conn.execute(f"CREATE DATABASE IF NOT EXISTS {db}")
    conn.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {db}.filings (
            cik               String,
            ticker            LowCardinality(String),
            company_name      String,
            form_type         LowCardinality(String),
            filing_date       Date,
            period_end        Date,
            revenue           Nullable(Float64),
            gross_profit      Nullable(Float64),
            operating_income  Nullable(Float64),
            net_income        Nullable(Float64),
            total_assets      Nullable(Float64),
            total_liabilities Nullable(Float64),
            total_equity      Nullable(Float64),
            retained_earnings Nullable(Float64),
            operating_cf      Nullable(Float64),
            capex             Nullable(Float64),
            ingested_at       DateTime DEFAULT now()
        ) ENGINE = ReplacingMergeTree(ingested_at)
        PARTITION BY toYear(filing_date)
        ORDER BY (ticker, filing_date, period_end)
        """
    )
    log.info("Schema ensured: %s.filings", db)
