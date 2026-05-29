import json
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, call

import pytest

from alphaguard.ingestion.downloader import sync_bulk_edgar
from alphaguard.models.financials import SyncResult

_USER_AGENT = "AlphaGuard/1.0 test@example.com"
_MOD = "alphaguard.ingestion.downloader"


def _make_submission_json(base_dir: Path, cik: str, filing_dates: list[str]) -> None:
    """Write a minimal SEC-format submission JSON to base_dir/submissions/."""
    submissions_dir = base_dir / "submissions"
    submissions_dir.mkdir(parents=True, exist_ok=True)
    payload = {"filings": {"recent": {"filingDate": filing_dates}}}
    (submissions_dir / f"CIK{cik}.json").write_text(json.dumps(payload))


def _patch_edgar(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Patch edgar.download_edgar_data and ancillary calls; return the dl mock."""
    dl = MagicMock()
    monkeypatch.setattr(f"{_MOD}.edgar.download_edgar_data", dl)
    monkeypatch.setattr(f"{_MOD}.edgar.set_identity", MagicMock())
    monkeypatch.setattr(f"{_MOD}.edgar.set_local_storage_path", MagicMock())
    monkeypatch.setattr(f"{_MOD}.time.sleep", MagicMock())
    return dl


class TestFullSync:
    def test_calls_download_edgar_data_with_all_archives(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        dl = _patch_edgar(monkeypatch)
        sync_bulk_edgar(tmp_path, _USER_AGENT)
        dl.assert_called_once_with(
            submissions=True, facts=True, reference=True, disable_progress=True
        )

    def test_counts_all_entries_when_no_since_date(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _patch_edgar(monkeypatch)
        _make_submission_json(tmp_path, "0000001", ["2023-01-03", "2022-06-15"])
        _make_submission_json(tmp_path, "0000002", ["2021-03-01"])
        result = sync_bulk_edgar(tmp_path, _USER_AGENT)
        assert result.index_entries_added == 3

    def test_returns_sync_result(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _patch_edgar(monkeypatch)
        result = sync_bulk_edgar(tmp_path, _USER_AGENT)
        assert isinstance(result, SyncResult)
        assert result.errors == []


class TestIncrementalSync:
    def test_calls_download_edgar_data_submissions_only(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        dl = _patch_edgar(monkeypatch)
        sync_bulk_edgar(tmp_path, _USER_AGENT, since_date=date(2023, 1, 1))
        dl.assert_called_once_with(
            submissions=True,
            facts=False,
            reference=False,
            disable_progress=True,
        )

    def test_since_date_filters_index_entries(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _patch_edgar(monkeypatch)
        # 3 dates: 2 on/after since_date, 1 before
        _make_submission_json(
            tmp_path, "0000001", ["2023-06-01", "2023-01-01", "2022-12-31"]
        )
        result = sync_bulk_edgar(tmp_path, _USER_AGENT, since_date=date(2023, 1, 1))
        assert result.index_entries_added == 2

    def test_since_date_exact_boundary_included(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _patch_edgar(monkeypatch)
        _make_submission_json(tmp_path, "0000001", ["2023-01-01"])
        result = sync_bulk_edgar(tmp_path, _USER_AGENT, since_date=date(2023, 1, 1))
        assert result.index_entries_added == 1


class TestSecUserAgent:
    def test_set_identity_called_with_user_agent(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _patch_edgar(monkeypatch)
        set_id = MagicMock()
        monkeypatch.setattr(f"{_MOD}.edgar.set_identity", set_id)
        sync_bulk_edgar(tmp_path, _USER_AGENT)
        set_id.assert_called_once_with(_USER_AGENT)


class TestRetry:
    def test_connection_error_after_3_retries(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        dl = _patch_edgar(monkeypatch)
        dl.side_effect = OSError("network failure")
        with pytest.raises(ConnectionError, match="3 attempts"):
            sync_bulk_edgar(tmp_path, _USER_AGENT)
        assert dl.call_count == 3

    def test_sleep_called_between_retries(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        dl = _patch_edgar(monkeypatch)
        sleep_mock = MagicMock()
        dl.side_effect = OSError("fail")
        monkeypatch.setattr(f"{_MOD}.time.sleep", sleep_mock)
        with pytest.raises(ConnectionError):
            sync_bulk_edgar(tmp_path, _USER_AGENT)
        assert sleep_mock.call_count == 2  # sleeps between attempts 1→2 and 2→3

    def test_sleep_uses_exponential_backoff(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        dl = _patch_edgar(monkeypatch)
        sleep_mock = MagicMock()
        dl.side_effect = OSError("fail")
        monkeypatch.setattr(f"{_MOD}.time.sleep", sleep_mock)
        with pytest.raises(ConnectionError):
            sync_bulk_edgar(tmp_path, _USER_AGENT)
        sleep_mock.assert_has_calls([call(2.0), call(4.0)])

    def test_no_sleep_on_first_attempt_success(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _patch_edgar(monkeypatch)
        sleep_mock = MagicMock()
        monkeypatch.setattr(f"{_MOD}.time.sleep", sleep_mock)
        sync_bulk_edgar(tmp_path, _USER_AGENT)
        sleep_mock.assert_not_called()


class TestPermissionError:
    def test_raises_if_not_writable(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _patch_edgar(monkeypatch)
        monkeypatch.setattr(f"{_MOD}.os.access", lambda *_: False)
        with pytest.raises(PermissionError, match="not writable"):
            sync_bulk_edgar(tmp_path, _USER_AGENT)


class TestArchiveBytes:
    def test_archive_bytes_reflects_submissions_dir_size(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _patch_edgar(monkeypatch)
        _make_submission_json(tmp_path, "0000001", ["2023-01-01"])
        result = sync_bulk_edgar(tmp_path, _USER_AGENT)
        assert result.archive_bytes_downloaded > 0

    def test_archive_bytes_zero_if_no_submissions_dir(
        self, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
    ) -> None:
        _patch_edgar(monkeypatch)
        result = sync_bulk_edgar(tmp_path, _USER_AGENT)
        assert result.archive_bytes_downloaded == 0
