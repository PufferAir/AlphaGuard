"""Tests for alphaguard.ingestion.entrypoint (alphaguard-sync CLI)."""
import json
from datetime import date
from unittest.mock import patch

import pytest

from alphaguard.models.financials import SyncResult

_SYNC_RESULT = SyncResult(
    archive_bytes_downloaded=123456,
    index_entries_added=42,
    errors=[],
)

_GOOD_ENV = {
    "EDGAR_DATA_DIR": "/tmp/edgar",
    "PARQUET_OUTPUT_DIR": "/tmp/parquet",
    "CLICKHOUSE_HOST": "localhost",
    "SEC_USER_AGENT": "AlphaGuard/1.0 test@example.com",
}


def _run_main(argv: list[str], env: dict[str, str] | None = None) -> None:
    """Invoke main() with patched sys.argv and optional env override."""
    with (
        patch("sys.argv", ["alphaguard-sync"] + argv),
        patch.dict("os.environ", env or _GOOD_ENV, clear=True),
        patch(
            "alphaguard.ingestion.entrypoint.sync_bulk_edgar",
            return_value=_SYNC_RESULT,
        ),
    ):
        from alphaguard.ingestion import entrypoint

        entrypoint.main()


def test_full_sync_exits_zero(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        _run_main([])
    assert exc_info.value.code == 0


def test_full_sync_prints_json(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        _run_main([])
    out = capsys.readouterr().out
    parsed = json.loads(out)
    assert parsed["archive_bytes_downloaded"] == 123456
    assert parsed["index_entries_added"] == 42
    assert parsed["errors"] == []


def test_incremental_sync_passes_since_date() -> None:
    with (
        patch("sys.argv", ["alphaguard-sync", "--since-date", "2026-05-01"]),
        patch.dict("os.environ", _GOOD_ENV, clear=True),
        patch(
            "alphaguard.ingestion.entrypoint.sync_bulk_edgar",
            return_value=_SYNC_RESULT,
        ) as mock_sync,
    ):
        from alphaguard.ingestion import entrypoint

        with pytest.raises(SystemExit):
            entrypoint.main()

    _called_since = mock_sync.call_args[0][2]
    assert _called_since == date(2026, 5, 1)


def test_full_sync_passes_none_since_date() -> None:
    with (
        patch("sys.argv", ["alphaguard-sync"]),
        patch.dict("os.environ", _GOOD_ENV, clear=True),
        patch(
            "alphaguard.ingestion.entrypoint.sync_bulk_edgar",
            return_value=_SYNC_RESULT,
        ) as mock_sync,
    ):
        from alphaguard.ingestion import entrypoint

        with pytest.raises(SystemExit):
            entrypoint.main()

    _called_since = mock_sync.call_args[0][2]
    assert _called_since is None


def test_invalid_since_date_exits_nonzero() -> None:
    with pytest.raises(SystemExit) as exc_info:
        _run_main(["--since-date", "not-a-date"])
    assert exc_info.value.code != 0


def test_missing_env_var_exits_nonzero() -> None:
    bad_env = {k: v for k, v in _GOOD_ENV.items() if k != "SEC_USER_AGENT"}
    with (
        patch("sys.argv", ["alphaguard-sync"]),
        patch.dict("os.environ", bad_env, clear=True),
    ):
        from alphaguard.ingestion import entrypoint

        with pytest.raises(SystemExit) as exc_info:
            entrypoint.main()
    assert exc_info.value.code != 0


def test_connection_error_exits_nonzero() -> None:
    with (
        patch("sys.argv", ["alphaguard-sync"]),
        patch.dict("os.environ", _GOOD_ENV, clear=True),
        patch(
            "alphaguard.ingestion.entrypoint.sync_bulk_edgar",
            side_effect=ConnectionError("SEC unreachable"),
        ),
    ):
        from alphaguard.ingestion import entrypoint

        with pytest.raises(SystemExit) as exc_info:
            entrypoint.main()
    assert exc_info.value.code != 0


def test_permission_error_exits_nonzero() -> None:
    with (
        patch("sys.argv", ["alphaguard-sync"]),
        patch.dict("os.environ", _GOOD_ENV, clear=True),
        patch(
            "alphaguard.ingestion.entrypoint.sync_bulk_edgar",
            side_effect=PermissionError("/data/edgar not writable"),
        ),
    ):
        from alphaguard.ingestion import entrypoint

        with pytest.raises(SystemExit) as exc_info:
            entrypoint.main()
    assert exc_info.value.code != 0
