from io import BytesIO

from fastapi.testclient import TestClient
from PIL import Image

from a100_worker.app import create_app


def test_worker_generates_t2v_and_serves_video_with_guidance(tmp_path):
    received = []

    def fake_render(settings, image, output, report):
        received.append((settings, image))
        report("Sampling step 1/30")
        output.write_bytes(b"video output")

    app = create_app(tmp_path, renderer=fake_render)
    app.state.executor.submit = lambda fn, *args: fn(*args)
    with TestClient(app) as client:
        response = client.post(
            "/jobs",
            data={"prompt": "A fox", "negative_prompt": "flicker", "guidance": "3.5",
                  "frames": "25", "width": "512", "height": "320", "seed": "5"},
        )
        assert response.status_code == 202
        job_id = response.json()["id"]
        status = client.get(f"/jobs/{job_id}").json()
        assert status["status"] == "complete"
        assert "Sampling step 1/30" in status["logs"]
        assert client.get(f"/jobs/{job_id}/video").content == b"video output"
    assert received[0][0]["negative_prompt"] == "flicker"
    assert received[0][0]["guidance"] == 3.5
    assert received[0][1] is None


def test_worker_accepts_uploaded_image_for_i2v(tmp_path):
    found = []

    def fake_render(settings, image, output, report):
        found.append(image is not None and image.is_file())
        output.write_bytes(b"video output")

    source = BytesIO()
    Image.new("RGB", (64, 64), "red").save(source, format="PNG")
    app = create_app(tmp_path, renderer=fake_render)
    app.state.executor.submit = lambda fn, *args: fn(*args)
    with TestClient(app) as client:
        response = client.post(
            "/jobs", data={"prompt": "A moving fox", "frames": "25",
                           "width": "512", "height": "320"},
            files={"image": ("reference.png", source.getvalue(), "image/png")},
        )
    assert response.status_code == 202
    assert found == [True]


def test_worker_rejects_invalid_frame_count_without_starting_gpu(tmp_path):
    app = create_app(tmp_path, renderer=lambda *args: None)
    with TestClient(app) as client:
        response = client.post("/jobs", data={"prompt": "A fox", "frames": "26"})
    assert response.status_code == 422
    assert "8n + 1" in response.json()["detail"]
    assert not list(tmp_path.iterdir())


def test_worker_accepts_custom_length_and_resolution_without_preset_cap(tmp_path):
    captured = []

    def fake_render(settings, image, output, report):
        captured.append(settings)
        output.write_bytes(b"video output")

    app = create_app(tmp_path, renderer=fake_render)
    app.state.executor.submit = lambda fn, *args: fn(*args)
    with TestClient(app) as client:
        assert client.get("/health").json()["max_frames"] is None
        assert client.get("/health").json()["custom_resolution"] is True
        response = client.post("/jobs", data={
            "prompt": "A fox", "frames": 481, "width": 1280, "height": 768,
        })
    assert response.status_code == 202
    assert len(captured) == 1
    assert captured[0]["frames"] == 481
    assert (captured[0]["width"], captured[0]["height"]) == (1280, 768)


def test_worker_reports_cached_cuda_weight_bytes(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    blobs = cache / "hub" / "models--diffusers--LTX-2.3-Diffusers" / "blobs"
    blobs.mkdir(parents=True)
    (blobs / "partial.incomplete").write_bytes(b"12345")
    shared_weight = cache / "shared-weight"
    shared_weight.write_bytes(b"weight-data")
    (blobs / "weight-link").symlink_to(shared_weight)
    monkeypatch.setenv("HF_HOME", str(cache))
    app = create_app(tmp_path / "jobs")
    job_id = "a" * 32
    app.state.jobs[job_id] = {
        "id": job_id, "status": "running", "logs": [], "log_offset": 0, "error": None,
    }
    with TestClient(app) as client:
        download = client.get(f"/jobs/{job_id}").json()["download"]
    assert download["cached_bytes"] == 16
    assert download["estimated_bytes"] > 100_000_000_000
