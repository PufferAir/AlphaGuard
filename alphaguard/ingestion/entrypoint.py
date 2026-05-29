import argparse
import json
import logging
import os
import sys
from datetime import date

from alphaguard.config import load_phase1_config
from alphaguard.ingestion.downloader import sync_bulk_edgar


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Sync SEC EDGAR bulk archive to local storage.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  Full sync (first run, ~30 GB):  alphaguard-sync\n"
            "  Incremental (submissions only):"
            " alphaguard-sync --since-date 2026-05-01\n"
        ),
    )
    parser.add_argument(
        "--since-date",
        metavar="YYYY-MM-DD",
        help="Only count filings on/after this date; skips facts/reference archives.",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    try:
        cfg = load_phase1_config()
    except ValueError as exc:
        sys.exit(f"Config error: {exc}")

    since: date | None = None
    if args.since_date:
        try:
            since = date.fromisoformat(args.since_date)
        except ValueError:
            sys.exit(f"Invalid --since-date '{args.since_date}': expected YYYY-MM-DD")

    logging.getLogger(__name__).info(
        "Starting %s sync → %s",
        "incremental" if since else "full",
        cfg.edgar_data_dir,
    )

    try:
        result = sync_bulk_edgar(cfg.edgar_data_dir, cfg.sec_user_agent, since)
    except PermissionError as exc:
        sys.exit(f"Permission error: {exc}")
    except ConnectionError as exc:
        sys.exit(f"Sync failed: {exc}")

    print(json.dumps(result.model_dump(), indent=2))
    sys.exit(0)
