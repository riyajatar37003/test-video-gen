import importlib
import sys
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest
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


def test_uploaded_voice_requires_transcript(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        response = client.post(
            "/api/jobs",
            data={"prompt": "A crane shot", "script": "Narration", "consent": "true"},
            files={"voice": ("sample.wav", b"RIFFsample", "audio/wav")},
        )
        assert response.status_code == 422
        assert "transcript" in response.json()["detail"].lower()


def test_uploaded_voice_requires_cloning_consent(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        response = client.post(
            "/api/jobs",
            data={"prompt": "A crane shot", "script": "Narration", "reference_text": "Sample words"},
            files={"voice": ("sample.wav", b"RIFFsample", "audio/wav")},
        )
    assert response.status_code == 422
    assert "permission" in response.json()["detail"].lower()
    assert not list(tmp_path.iterdir())


def test_lip_sync_requires_narration_script(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        response = client.post("/api/jobs", data={"prompt": "A speaking person", "lip_sync": "true"})
        assert response.status_code == 422
        assert "words to speak" in response.json()["detail"].lower()
        assert not list(tmp_path.iterdir())


def test_default_voice_and_lip_sync_can_be_queued_without_cloning_consent(tmp_path):
    app = create_app(tmp_path)
    calls = []
    app.state.executor.submit = lambda fn, *args: calls.append(args)
    with TestClient(app) as client:
        for lip_sync in ("false", "true"):
            response = client.post(
                "/api/jobs",
                data={"prompt": "A person speaking", "script": "Hello there", "lip_sync": lip_sync},
            )
            assert response.status_code == 202
            assert response.json()["lip_sync"] is (lip_sync == "true")
    assert all(args[3] is None for args in calls)


def test_job_streams_video_engine_logs_to_status_and_disk(tmp_path, monkeypatch):
    app_module = importlib.import_module("studio.app")
    runtime = tmp_path / "ltx-2-mlx"
    (runtime / ".venv").mkdir(parents=True)
    (tmp_path / "models" / "ltx-2.3-q4").mkdir(parents=True)
    monkeypatch.setenv("VIDEO_RUNTIME", str(runtime))

    def video_engine(command, timeout=3600, on_output=None):
        if "--output" in command:
            if on_output:
                on_output("Loading model")
                on_output("Rendering frame 1/25")
            Path(command[command.index("--output") + 1]).touch()
        return ""

    monkeypatch.setattr(app_module, "run_command", video_engine)
    app = create_app(tmp_path / "jobs")
    app.state.executor.submit = lambda fn, *args: fn(*args)
    with TestClient(app) as client:
        response = client.post("/api/jobs", data={"prompt": "A fox in a meadow"})
        job = client.get(f"/api/jobs/{response.json()['id']}").json()
    assert job["status"] == "complete"
    assert any("Rendering frame 1/25" in line for line in job["logs"])
    assert "Rendering frame 1/25" in (tmp_path / "jobs" / job["id"] / "render.log").read_text()


def test_local_guided_video_has_no_hardcoded_timeout(tmp_path, monkeypatch):
    app_module = importlib.import_module("studio.app")
    runtime = tmp_path / "ltx-2-mlx"
    (runtime / ".venv").mkdir(parents=True)
    (tmp_path / "models" / "ltx-2.3-q4").mkdir(parents=True)
    monkeypatch.setenv("VIDEO_RUNTIME", str(runtime))
    timeouts = []

    def video_engine(command, timeout=3600, on_output=None):
        timeouts.append(timeout)
        Path(command[command.index("--output") + 1]).write_bytes(b"video")
        return ""

    monkeypatch.setattr(app_module, "run_command", video_engine)
    app = create_app(tmp_path / "jobs")
    app.state.executor.submit = lambda fn, *args: fn(*args)
    with TestClient(app) as client:
        response = client.post("/api/jobs", data={"prompt": "A fox in a meadow"})
    assert response.json()["status"] == "complete"
    assert timeouts == [None]


def test_local_video_can_opt_in_to_a_timeout(tmp_path, monkeypatch):
    app_module = importlib.import_module("studio.app")
    runtime = tmp_path / "ltx-2-mlx"
    (runtime / ".venv").mkdir(parents=True)
    (tmp_path / "models" / "ltx-2.3-q4").mkdir(parents=True)
    monkeypatch.setenv("VIDEO_RUNTIME", str(runtime))
    monkeypatch.setenv("FRAMEFORGE_RENDER_TIMEOUT_SECONDS", "21600")
    timeouts = []

    def video_engine(command, timeout=3600, on_output=None):
        timeouts.append(timeout)
        Path(command[command.index("--output") + 1]).write_bytes(b"video")
        return ""

    monkeypatch.setattr(app_module, "run_command", video_engine)
    app = create_app(tmp_path / "jobs")
    app.state.executor.submit = lambda fn, *args: fn(*args)
    with TestClient(app) as client:
        response = client.post("/api/jobs", data={"prompt": "A fox in a meadow"})
    assert response.json()["status"] == "complete"
    assert timeouts == [21600]


def test_job_status_shows_engine_output_before_video_is_finished(tmp_path, monkeypatch):
    app_module = importlib.import_module("studio.app")
    runtime = tmp_path / "ltx-2-mlx"
    (runtime / ".venv").mkdir(parents=True)
    (tmp_path / "models" / "ltx-2.3-q4").mkdir(parents=True)
    monkeypatch.setenv("VIDEO_RUNTIME", str(runtime))
    first_line, resume = Event(), Event()

    def slow_engine(command, timeout=3600, on_output=None):
        on_output("Rendering frame 1/25")
        first_line.set()
        assert resume.wait(3)
        Path(command[command.index("--output") + 1]).touch()
        return ""

    monkeypatch.setattr(app_module, "run_command", slow_engine)
    app = create_app(tmp_path / "jobs")
    try:
        with TestClient(app) as client:
            response = client.post("/api/jobs", data={"prompt": "A fox in a meadow"})
            assert first_line.wait(2)
            status = client.get(f"/api/jobs/{response.json()['id']}").json()
            assert status["status"] == "running"
            assert "Rendering frame 1/25" in "\n".join(status["logs"])
    finally:
        resume.set()


def test_completed_job_and_video_survive_server_restart(tmp_path, monkeypatch):
    app_module = importlib.import_module("studio.app")
    runtime = tmp_path / "ltx-2-mlx"
    (runtime / ".venv").mkdir(parents=True)
    (tmp_path / "models" / "ltx-2.3-q4").mkdir(parents=True)
    monkeypatch.setenv("VIDEO_RUNTIME", str(runtime))

    def video_engine(command, timeout=3600, on_output=None):
        Path(command[command.index("--output") + 1]).write_bytes(b"generated video")
        return ""

    monkeypatch.setattr(app_module, "run_command", video_engine)
    data_dir = tmp_path / "jobs"
    app = create_app(data_dir)
    app.state.executor.submit = lambda fn, *args: fn(*args)
    with TestClient(app) as client:
        job = client.post("/api/jobs", data={"prompt": "A fox in a meadow"}).json()
        assert job["status"] == "complete"
    with TestClient(create_app(data_dir)) as client:
        assert client.get(f"/api/jobs/{job['id']}").json()["status"] == "complete"
        assert client.get(f"/api/jobs/{job['id']}/video").content == b"generated video"


def test_default_voice_uses_public_preset_without_gated_download(tmp_path, monkeypatch):
    app_module = importlib.import_module("studio.app")
    monkeypatch.setattr(
        app_module, "importlib",
        SimpleNamespace(util=SimpleNamespace(find_spec=lambda name: object())),
    )
    runtime = tmp_path / "ltx-2-mlx"
    (runtime / ".venv").mkdir(parents=True)
    (tmp_path / "models" / "ltx-2.3-q4").mkdir(parents=True)
    preset = tmp_path / "csm" / "prompts" / "conversational_a.wav"
    preset.parent.mkdir(parents=True)
    preset.touch()
    requested_files = []

    def cached_prompt(repo, files):
        requested_files.append((repo, files))
        return preset.parent.parent

    monkeypatch.setattr(
        app_module, "download_snapshot", cached_prompt,
    )
    monkeypatch.setenv("VIDEO_RUNTIME", str(runtime))
    commands = []

    def run_without_models(command, timeout=3600, on_output=None):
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
        response = client.post("/api/jobs", data={"prompt": "A person speaking", "script": "Hello"})
        assert response.status_code == 202
        assert response.json()["status"] == "complete"
        assert response.json()["audio"].endswith("/audio")
    speech = next(cmd for cmd in commands if "mlx_audio.tts.generate" in cmd)
    assert speech[speech.index("--ref_audio") + 1] == str(preset)
    assert speech[speech.index("--ref_text") + 1].startswith("like revising for an exam")
    assert [cmd[0] for cmd in commands] == ["uv", sys.executable, "ffmpeg"]
    assert requested_files == [("mlx-community/csm-1b", ["prompts/conversational_a.wav"])]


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


@pytest.mark.parametrize("clone_voice", [True, False])
def test_missing_voice_runtime_fails_before_model_download(tmp_path, monkeypatch, clone_voice):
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
            data={"prompt": "A person speaking", "script": "Hi",
                  **({"reference_text": "My voice", "consent": "true"} if clone_voice else {})},
            files={"voice": ("sample.wav", b"RIFFsample", "audio/wav")} if clone_voice else None,
        )
    assert response.json()["status"] == "failed"
    assert "--extra voice" in response.json()["error"]


@pytest.mark.parametrize("clone_voice", [True, False])
def test_lip_sync_runs_after_speech_and_remuxes_original_voice(tmp_path, monkeypatch, clone_voice):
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
    preset = tmp_path / "csm" / "prompts" / "conversational_a.wav"
    preset.parent.mkdir(parents=True)
    preset.touch()
    monkeypatch.setattr(
        app_module, "download_snapshot",
        lambda repo, files: preset.parent.parent if repo == "mlx-community/csm-1b" else None,
    )
    monkeypatch.setenv("VIDEO_RUNTIME", str(runtime))
    commands = []

    def run_without_models(command, timeout=3600, on_output=None):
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
                "prompt": "A person speaking", "script": "Hello", "lip_sync": "true",
                **({"reference_text": "This is my voice", "consent": "true"} if clone_voice else {}),
            },
            files={"voice": ("sample.wav", b"RIFFsample", "audio/wav")} if clone_voice else None,
        )
    assert response.json()["status"] == "complete"
    job_id = response.json()["id"]
    lipdub_index = next(i for i, cmd in enumerate(commands) if "lipdub" in cmd)
    assert any("mlx_audio.tts.generate" in cmd for cmd in commands[:lipdub_index])
    speech = next(cmd for cmd in commands if "mlx_audio.tts.generate" in cmd)
    assert speech[speech.index("--ref_audio") + 1] == (
        str(tmp_path / "jobs" / job_id / "reference.wav") if clone_voice else str(preset)
    )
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

    def gated_download(command, timeout=3600, on_output=None):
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
