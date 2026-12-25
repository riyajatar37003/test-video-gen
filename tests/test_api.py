from fastapi.testclient import TestClient

from studio.app import create_app


def test_model_registry_and_defaults(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        response = client.get("/api/models")
        assert response.status_code == 200
        assert response.json()["video"]["ltx-2.3-q4"]["repo"] == "dgrauet/ltx-2.3-mlx-q4"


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


def test_unknown_job_is_not_a_file_browser(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        assert client.get("/api/jobs/../../etc/passwd").status_code in (404, 422)
        assert client.get("/api/jobs/unknown").status_code == 404
