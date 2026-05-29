import os
from pathlib import Path

from pydantic import BaseModel

_REQUIRED_VARS = (
    "EDGAR_DATA_DIR",
    "PARQUET_OUTPUT_DIR",
    "CLICKHOUSE_HOST",
    "SEC_USER_AGENT",
)


class Phase1Config(BaseModel):
    edgar_data_dir: Path  # EDGAR_DATA_DIR
    parquet_output_dir: Path  # PARQUET_OUTPUT_DIR
    clickhouse_host: str  # CLICKHOUSE_HOST
    clickhouse_port: int  # CLICKHOUSE_PORT, default 9000
    clickhouse_db: str  # CLICKHOUSE_DB, default "alphaguard"
    sec_user_agent: str  # SEC_USER_AGENT (required by SEC ToS)
    workers: int  # PARSE_WORKERS, default os.cpu_count()
    lookback_years: int = 10  # filings older than (today - lookback_years) are skipped


def load_phase1_config() -> Phase1Config:
    """Load config from environment.

    Raises ValueError listing all missing required vars.
    """
    missing = [v for v in _REQUIRED_VARS if not os.getenv(v)]
    if missing:
        raise ValueError(f"Missing required env vars: {', '.join(missing)}")

    workers_env = os.getenv("PARSE_WORKERS")
    workers = int(workers_env) if workers_env else (os.cpu_count() or 4)

    return Phase1Config(
        edgar_data_dir=os.environ["EDGAR_DATA_DIR"],
        parquet_output_dir=os.environ["PARQUET_OUTPUT_DIR"],
        clickhouse_host=os.environ["CLICKHOUSE_HOST"],
        clickhouse_port=int(os.getenv("CLICKHOUSE_PORT", "9000")),
        clickhouse_db=os.getenv("CLICKHOUSE_DB", "alphaguard"),
        sec_user_agent=os.environ["SEC_USER_AGENT"],
        workers=workers,
        lookback_years=int(os.getenv("LOOKBACK_YEARS", "10")),
    )
