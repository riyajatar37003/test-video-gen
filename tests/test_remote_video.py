from pathlib import Path

import httpx
import pytest
from PIL import Image

from studio.remote_video import generate


def test_client_forwards_controls_and_streams_remote_logs(tmp_path, capsys):
    requests = []
    states = iter([
        {"id": "remote-job", "status": "running", "logs": ["Loading CUDA weights"],
         "download": {"cached_bytes": 1_500_000_000, "estimated_bytes": 101_000_000_000}},
        {"id": "remote-job", "status": "complete",
         "logs": ["Loading CUDA weights", "Sampling step 1/30"]},
    ])

    def fake_server(request):
        requests.append(request)
        if request.method == "POST":
            return httpx.Response(202, json={"id": "remote-job"})
        if request.url.path == "/jobs/remote-job/video":
            return httpx.Response(200, content=b"video output")
        return httpx.Response(200, json=next(states))

    output = tmp_path / "video.mp4"
    with httpx.Client(transport=httpx.MockTransport(fake_server)) as client:
        generate(
            "http://127.0.0.1:8800", "A fox", "flicker", 3.5, 25, 512, 320, 5,
            output, client=client, poll_interval=0,
        )
    assert output.read_bytes() == b"video output"
    assert b"flicker" in requests[0].read()
    assert b"3.5" in requests[0].read()
    output_text = capsys.readouterr().out
    assert "Sampling step 1/30" in output_text
    assert "A100 model cache 1.5 / ~101.0 GB" in output_text


def test_client_reports_remote_failure(tmp_path):
    def fake_server(request):
        if request.method == "POST":
            return httpx.Response(202, json={"id": "remote-job"})
        return httpx.Response(200, json={"status": "failed", "error": "CUDA out of memory", "logs": []})

    with httpx.Client(transport=httpx.MockTransport(fake_server)) as client:
        with pytest.raises(RuntimeError, match="CUDA out of memory"):
            generate("http://127.0.0.1:8800", "A fox", "", 3, 25, 512, 320, 5,
                     Path(tmp_path / "video.mp4"), client=client, poll_interval=0)


def test_client_uploads_reference_image_to_worker(tmp_path):
    reference = tmp_path / "reference.png"
    Image.new("RGB", (32, 32), "red").save(reference)
    uploads = []

    def fake_server(request):
        if request.method == "POST":
            uploads.append(request.read())
            return httpx.Response(202, json={"id": "remote-job"})
        if request.url.path.endswith("/video"):
            return httpx.Response(200, content=b"video output")
        return httpx.Response(200, json={"status": "complete", "logs": []})

    with httpx.Client(transport=httpx.MockTransport(fake_server)) as client:
        generate("http://127.0.0.1:8800", "A fox", "", 3, 25, 512, 320, 5,
                 tmp_path / "video.mp4", image=reference, client=client, poll_interval=0)
    assert b'filename="reference.png"' in uploads[0]
    assert b"image/png" in uploads[0]


def test_client_rejects_non_local_endpoint(tmp_path):
    with pytest.raises(ValueError, match="local Element AI tunnel"):
        generate("http://example.org:8800", "A fox", "", 3, 25, 512, 320, 5,
                 Path(tmp_path / "video.mp4"))
