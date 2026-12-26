import importlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from studio.app import create_app
from studio.pipeline import RenderRequest


def test_a100_model_accepts_existing_short_shot_controls():
    RenderRequest("A fox walking", "flicker", 3.0, "ltx-2.3-a100", 25, 512, 320, 5).validate()


def test_ten_second_shot_is_not_limited_by_machine_preset():
    RenderRequest("A fox walking", "", 3.0, "ltx-2.3-a100", 241, 512, 320, 5).validate()
    RenderRequest("A fox walking", "", 3.0, "ltx-2.3-q4", 241, 512, 320, 5).validate()


def test_a100_render_request_accepts_custom_length_and_resolution():
    RenderRequest("A fox walking", "", 3.0, "ltx-2.3-a100", 481, 1280, 768, 5).validate()


def test_a100_ten_second_request_can_be_queued_without_local_runtime(tmp_path, monkeypatch):
    monkeypatch.setenv("FRAMEFORGE_A100_URL", "http://127.0.0.1:8800")
    app = create_app(tmp_path)
    calls = []
    app.state.executor.submit = lambda fn, *args: calls.append(args)
    with TestClient(app) as client:
        response = client.post("/api/jobs", data={
            "prompt": "A fox walking", "model": "ltx-2.3-a100",
            "frames": 241, "width": 512, "height": 320,
        })
    assert response.status_code == 202
    assert len(calls) == 1
    assert calls[0][1].frames == 241


def test_a100_requires_local_tunnel_before_queuing(tmp_path, monkeypatch):
    monkeypatch.delenv("FRAMEFORGE_A100_URL", raising=False)
    with TestClient(create_app(tmp_path)) as client:
        response = client.post("/api/jobs", data={"prompt": "A fox walking", "model": "ltx-2.3-a100"})
    assert response.status_code == 422
    assert "A100" in response.json()["detail"]
    assert not list(tmp_path.iterdir())


def test_a100_video_runs_without_local_mlx_weights(tmp_path, monkeypatch):
    app_module = importlib.import_module("studio.app")
    monkeypatch.setenv("FRAMEFORGE_A100_URL", "http://127.0.0.1:8800")
    monkeypatch.delenv("VIDEO_RUNTIME", raising=False)
    commands = []

    def remote_command(command, timeout=3600, on_output=None):
        commands.append(command)
        assert timeout is None
        assert ["-m", "studio.remote_video"] == command[1:3]
        assert "--negative-prompt" in command
        assert "--guidance" in command
        if on_output:
            on_output("A100 sampling step 1/30")
        Path(command[command.index("--output") + 1]).write_bytes(b"remote mp4")
        return ""

    monkeypatch.setattr(app_module, "run_command", remote_command)
    app = create_app(tmp_path)
    app.state.executor.submit = lambda fn, *args: fn(*args)
    with TestClient(app) as client:
        response = client.post(
            "/api/jobs",
            data={"prompt": "A fox walking", "model": "ltx-2.3-a100", "frames": "25",
                  "width": "512", "height": "320"},
        )
        assert response.status_code == 202
        assert response.json()["status"] == "complete"
        assert any("A100 sampling" in line for line in response.json()["logs"])
        assert client.get(response.json()["video"]).content == b"remote mp4"
    assert len(commands) == 1


def test_a100_lip_sync_is_not_claimed_supported(tmp_path, monkeypatch):
    monkeypatch.setenv("FRAMEFORGE_A100_URL", "http://127.0.0.1:8800")
    with TestClient(create_app(tmp_path)) as client:
        response = client.post(
            "/api/jobs",
            data={"prompt": "A talking fox", "model": "ltx-2.3-a100",
                  "script": "Hello", "lip_sync": "true"},
        )
    assert response.status_code == 422
    assert "Lip-sync" in response.json()["detail"]


def test_a100_status_does_not_show_fake_local_model_download_progress(tmp_path):
    app = create_app(tmp_path)
    app.state.jobs["sample"] = {
        "id": "sample", "status": "running", "stage": "Generating video on A100",
        "model": "ltx-2.3-a100", "logs": [], "error": None,
    }
    with TestClient(app) as client:
        assert client.get("/api/jobs/sample").json()["download"] is None


def test_a100_setup_link_has_local_instructions(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        response = client.get("/docs/A100.md")
    assert response.status_code == 200
    assert "EAI_DRY_RUN=1" in response.text


def test_ui_script_is_not_cached_across_model_selector_changes(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        response = client.get("/static/app.js")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
