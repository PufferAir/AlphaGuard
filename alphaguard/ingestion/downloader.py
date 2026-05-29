import json
import logging
import os
import time
from datetime import date
from pathlib import Path
from typing import Any

import edgar

from alphaguard.models.financials import SyncResult

log = logging.getLogger(__name__)

_MAX_RETRIES = 3
_RETRY_BASE_DELAY = 2.0  # seconds; actual delay = base * 2**attempt


def sync_bulk_edgar(
    data_dir: Path,
    sec_user_agent: str,
    since_date: date | None = None,
) -> SyncResult:
    """Sync SEC EDGAR bulk submissions archive to data_dir.

    Uses edgartools bulk download. If since_date is provided, only the
    submissions archive is re-downloaded (incremental); facts and reference
    archives are skipped. index_entries_added counts only filings with
    filing_date >= since_date. With since_date=None, all three archives are
    downloaded and all entries are counted (full sync).

    Raises:
        ConnectionError: If SEC servers are unreachable after 3 retries.
        PermissionError: If data_dir is not writable.
    """
    data_dir.mkdir(parents=True, exist_ok=True)
    if not os.access(data_dir, os.W_OK):
        raise PermissionError(f"data_dir is not writable: {data_dir}")

    edgar.set_identity(sec_user_agent)
    edgar.set_local_storage_path(data_dir)

    last_exc: Exception | None = None
    for attempt in range(_MAX_RETRIES):
        try:
            if since_date is None:
                edgar.download_edgar_data(
                    submissions=True,
                    facts=True,
                    reference=True,
                    disable_progress=True,
                )
            else:
                edgar.download_edgar_data(
                    submissions=True,
                    facts=False,
                    reference=False,
                    disable_progress=True,
                )
            break
        except Exception as exc:
            last_exc = exc
            if attempt < _MAX_RETRIES - 1:
                delay = _RETRY_BASE_DELAY * (2**attempt)
                log.warning(
                    "EDGAR download attempt %d/%d failed: %s — retrying in %.1fs",
                    attempt + 1,
                    _MAX_RETRIES,
                    exc,
                    delay,
                )
                time.sleep(delay)
    else:
        raise ConnectionError(
            f"SEC EDGAR unreachable after {_MAX_RETRIES} attempts"
        ) from last_exc

    submissions_dir = data_dir / "submissions"
    return SyncResult(
        archive_bytes_downloaded=_dir_size(submissions_dir),
        index_entries_added=_count_index_entries(submissions_dir, since_date),
        errors=[],
    )


def _count_index_entries(
    submissions_dir: Path, since_date: date | None
) -> int:
    """Count filing entries in submissions_dir, optionally filtered by since_date."""
    count = 0
    if not submissions_dir.exists():
        return count
    for json_path in submissions_dir.glob("CIK*.json"):
        try:
            data: Any = json.loads(json_path.read_bytes())
            dates: list[str] = (
                data.get("filings", {}).get("recent", {}).get("filingDate", [])
            )
            for d_str in dates:
                if since_date is None or date.fromisoformat(d_str) >= since_date:
                    count += 1
        except Exception as exc:
            log.warning(
                "Skipping malformed submission file %s: %s", json_path.name, exc
            )
    return count


def _dir_size(path: Path) -> int:
    """Return total bytes of all files under path."""
    if not path.exists():
        return 0
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
