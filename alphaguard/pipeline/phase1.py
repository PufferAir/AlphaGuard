import json
import logging
import os
import sys

from clickhouse_driver import Client

from alphaguard.config import Phase1Config, load_phase1_config
from alphaguard.db.loader import load_to_clickhouse
from alphaguard.db.schema import create_schema
from alphaguard.ingestion.downloader import sync_bulk_edgar
from alphaguard.ingestion.parser import parse_universe
from alphaguard.ingestion.writer import write_parquet
from alphaguard.models.financials import PipelineResult

log = logging.getLogger(__name__)


def run_phase1(config: Phase1Config) -> PipelineResult:
    """Execute full Phase 1 pipeline: sync → parse → write → load.

    Soft parse failures are accumulated in the result; sync/write/load errors
    raise immediately.
    """
    log.info("Phase 1 starting — edgar_data_dir=%s", config.edgar_data_dir)

    log.info("Stage 1/4: syncing EDGAR bulk archive …")
    sync_result = sync_bulk_edgar(config.edgar_data_dir, config.sec_user_agent)
    log.info(
        "Stage 1/4 done — %d entries, %d bytes",
        sync_result.index_entries_added,
        sync_result.archive_bytes_downloaded,
    )

    log.info(
        "Stage 2/4: parsing universe — %d workers, %d-year lookback …",
        config.workers,
        config.lookback_years,
    )
    filings, parse_failures = parse_universe(
        config.edgar_data_dir, config.workers, config.lookback_years
    )
    log.info("Stage 2/4 done — %d parsed, %d failures", len(filings), parse_failures)

    log.info("Stage 3/4: writing Parquet → %s …", config.parquet_output_dir)
    written = write_parquet(filings, config.parquet_output_dir)
    log.info("Stage 3/4 done — %d files written", len(written))

    log.info(
        "Stage 4/4: loading to ClickHouse %s:%d/%s …",
        config.clickhouse_host,
        config.clickhouse_port,
        config.clickhouse_db,
    )
    conn = Client(config.clickhouse_host, port=config.clickhouse_port)
    try:
        create_schema(conn, config.clickhouse_db)
        load_result = load_to_clickhouse(
            config.parquet_output_dir, conn, config.clickhouse_db
        )
    finally:
        conn.disconnect()
    log.info(
        "Stage 4/4 done — %d rows inserted, %d skipped, %d errors",
        load_result.rows_inserted,
        load_result.rows_skipped,
        len(load_result.errors),
    )

    return PipelineResult(
        sync=sync_result,
        parsed=len(filings),
        parse_failures=parse_failures,
        load=load_result,
    )


def main() -> None:
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stdout,
    )
    try:
        cfg = load_phase1_config()
    except ValueError as exc:
        sys.exit(f"Config error: {exc}")

    try:
        result = run_phase1(cfg)
    except Exception:
        log.exception("Pipeline failed")
        sys.exit(1)

    print(json.dumps(result.model_dump(), indent=2))
    sys.exit(0)


if __name__ == "__main__":
    main()
