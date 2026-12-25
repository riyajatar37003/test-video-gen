import importlib
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from studio.app import create_app
from studio.pipeline import LIPDUB_FILES, LIPDUB_LORA_FILE


def test_model_registry_and_defaults(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        response = client.get("/api/models")
        assert response.status_code == 200
        assert response.json()["video"]["ltx-2.3-q4"]["repo"] == "dgrauet/ltx-2.3-mlx-q4"
        assert response.json()["lip_sync"]["dub-it"]["repo"] == "Lightricks/LTX-2.3-22b-IC-LoRA-DubIt"


def test_submit_rejects_bad_frame_count_without_starting_job(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        response = client.post("/api/jobs", data={"prompt": "A crane shot", "frames": 48})
        assert response.status_code == 422
        assert "8n + 1" in response.json()["detail"]


def test_voice_requires_reference_and_transcript(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        response = client.post("/api/jobs", data={"prompt": "A crane shot", "script": "Narration"})
        assert response.status_code == 422
        assert "reference" in response.json()["detail"].lower()


def test_lip_sync_requires_consent_and_a_cloned_voice(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        response = client.post("/api/jobs", data={"prompt": "A speaking person", "lip_sync": "true"})
        assert response.status_code == 422
        assert "voice" in response.json()["detail"].lower()
        assert not list(tmp_path.iterdir())


def test_lip_sync_job_is_queued_only_with_consented_voice(tmp_path):
    app = create_app(tmp_path)
    calls = []
    app.state.executor.submit = lambda fn, *args: calls.append((fn, args))
    with TestClient(app) as client:
        response = client.post(
            "/api/jobs",
            data={
                "prompt": "A person speaking", "script": "Hello there",
                "reference_text": "This is my voice", "consent": "true", "lip_sync": "true",
            },
            files={"voice": ("sample.wav", b"RIFFsample", "audio/wav")},
        )
    assert response.status_code == 202
    assert response.json()["lip_sync"] is True
    assert calls[0][1][-1] is True


def test_missing_voice_runtime_fails_before_model_download(tmp_path, monkeypatch):
    app = create_app(tmp_path)
    app.state.executor.submit = lambda fn, *args: fn(*args)
    app_module = importlib.import_module("studio.app")
    monkeypatch.setattr(
        app_module, "importlib",
        SimpleNamespace(util=SimpleNamespace(find_spec=lambda name: None)),
        raising=False,
    )
    def reject_download(*args, **kwargs):
        raise RuntimeError("Download started before checking voice runtime")

    monkeypatch.setattr(app_module, "run_command", reject_download)
    with TestClient(app) as client:
        response = client.post(
            "/api/jobs",
            data={"prompt": "A person speaking", "script": "Hi", "reference_text": "My voice", "consent": "true"},
            files={"voice": ("sample.wav", b"RIFFsample", "audio/wav")},
        )
    assert response.json()["status"] == "failed"
    assert "--extra voice" in response.json()["error"]


def test_lip_sync_runs_after_cloning_and_remuxes_original_voice(tmp_path, monkeypatch):
    app_module = importlib.import_module("studio.app")
    monkeypatch.setattr(
        app_module, "importlib",
        SimpleNamespace(util=SimpleNamespace(find_spec=lambda name: object())),
    )
    runtime = tmp_path / "ltx-2-mlx"
    (runtime / ".venv").mkdir(parents=True)
    model = tmp_path / "models" / "ltx-2.3-q4"
    model.mkdir(parents=True)
    for filename in LIPDUB_FILES:
        (model / filename).touch()
    lora = tmp_path / "models" / "lipdub-lora"
    lora.mkdir()
    (lora / LIPDUB_LORA_FILE).touch()
    monkeypatch.setenv("VIDEO_RUNTIME", str(runtime))
    commands = []

    def run_without_models(command, timeout=3600):
        commands.append(command)
        if "--output_path" in command:
            (Path(command[command.index("--output_path") + 1]) / "narration.wav").touch()
        elif "--output" in command:
            Path(command[command.index("--output") + 1]).touch()
        elif command[0] == "ffmpeg":
            Path(command[-1]).touch()
        return ""

    monkeypatch.setattr(app_module, "run_command", run_without_models)
    app = create_app(tmp_path / "jobs")
    app.state.executor.submit = lambda fn, *args: fn(*args)
    with TestClient(app) as client:
        response = client.post(
            "/api/jobs",
            data={
                "prompt": "A person speaking", "script": "Hello", "reference_text": "This is my voice",
                "consent": "true", "lip_sync": "true",
            },
            files={"voice": ("sample.wav", b"RIFFsample", "audio/wav")},
        )
    assert response.json()["status"] == "complete"
    job_id = response.json()["id"]
    lipdub_index = next(i for i, cmd in enumerate(commands) if "lipdub" in cmd)
    assert any("mlx_audio.tts.generate" in cmd for cmd in commands[:lipdub_index])
    assert any(str(tmp_path / "jobs" / job_id / "dub-reference.mp4") == cmd[-1] for cmd in commands[:lipdub_index])
    assert commands[-1][0] == "ffmpeg"
    assert str(tmp_path / "jobs" / job_id / "narration.wav") in commands[-1]
    assert (tmp_path / "jobs" / job_id / "final.mp4").is_file()


def test_gated_lipdub_model_stops_before_video_generation(tmp_path, monkeypatch):
    app_module = importlib.import_module("studio.app")
    monkeypatch.setattr(
        app_module, "importlib",
        SimpleNamespace(util=SimpleNamespace(find_spec=lambda name: object())),
    )
    runtime = tmp_path / "ltx-2-mlx"
    (runtime / ".venv").mkdir(parents=True)
    (tmp_path / "models" / "ltx-2.3-q4").mkdir(parents=True)
    monkeypatch.setenv("VIDEO_RUNTIME", str(runtime))
    commands = []

    def gated_download(command, timeout=3600):
        commands.append(command)
        raise RuntimeError("403 GatedRepoError")

    monkeypatch.setattr(app_module, "run_command", gated_download)
    app = create_app(tmp_path / "jobs")
    app.state.executor.submit = lambda fn, *args: fn(*args)
    with TestClient(app) as client:
        response = client.post(
            "/api/jobs",
            data={
                "prompt": "A person speaking", "script": "Hello", "reference_text": "This is my voice",
                "consent": "true", "lip_sync": "true",
            },
            files={"voice": ("sample.wav", b"RIFFsample", "audio/wav")},
        )
    assert response.json()["status"] == "failed"
    assert "accept its license" in response.json()["error"]
    assert len(commands) == 1
    assert commands[0][commands[0].index("--repo") + 1] == "Lightricks/LTX-2.3-22b-IC-LoRA-DubIt"


def test_unknown_job_is_not_a_file_browser(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        assert client.get("/api/jobs/../../etc/passwd").status_code in (404, 422)
        assert client.get("/api/jobs/unknown").status_code == 404


def test_job_status_reports_cached_model_bytes(tmp_path, monkeypatch):
    cache = tmp_path / "hub" / "models--dgrauet--ltx-2.3-mlx-q4" / "blobs"
    cache.mkdir(parents=True)
    (cache / "partial.incomplete").write_bytes(b"12345")
    (cache / "completed").write_bytes(b"123")
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "hub"))
    app = create_app(tmp_path / "jobs")
    app.state.jobs["sample"] = {
        "id": "sample", "status": "running", "stage": "Downloading model weights",
        "model": "ltx-2.3-q4", "error": None,
    }
    with TestClient(app) as client:
        download = client.get("/api/jobs/sample").json()["download"]
    assert download["video_cached_bytes"] == 8
    assert download["video_estimated_bytes"] > 8
    assert download["text_cached_bytes"] == 0
