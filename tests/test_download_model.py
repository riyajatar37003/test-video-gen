from pathlib import Path

import httpx
import pytest

from studio.download_model import download_snapshot


def test_resumes_snapshot_after_stream_is_cut(tmp_path):
    attempts = []
    delays = []

    def interrupted_download(**kwargs):
        attempts.append(kwargs)
        if len(attempts) == 1:
            raise httpx.RemoteProtocolError("peer closed connection mid-file")
        return str(tmp_path)

    result = download_snapshot(
        "example/model", ["transformer-dev.safetensors"],
        fetch=interrupted_download, pause=delays.append,
    )
    assert result == Path(tmp_path)
    assert len(attempts) == 2
    assert attempts[0] == attempts[1]
    assert delays == [1]


def test_does_not_retry_non_network_errors(tmp_path):
    attempts = []

    def unauthorized(**kwargs):
        attempts.append(kwargs)
        raise ValueError("invalid repository")

    with pytest.raises(ValueError, match="invalid repository"):
        download_snapshot("bad/model", ["config.json"], fetch=unauthorized, pause=lambda _: None)
    assert len(attempts) == 1


def test_lipdub_extra_files_use_the_existing_model_revision(tmp_path):
    calls = []

    def fetch(**kwargs):
        calls.append(kwargs)
        return str(tmp_path)

    download_snapshot("example/model", ["upscaler.safetensors"], revision="f" * 40, fetch=fetch)
    assert calls[0]["revision"] == "f" * 40
