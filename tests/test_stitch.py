import importlib
import json
import os
import subprocess
import time
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from studio.app import create_app


def make_clip(path: Path, color: str, size: str, fps: int, audio: bool = False) -> None:
    command = [
        "ffmpeg", "-v", "error", "-y", "-f", "lavfi",
        "-i", f"color=c={color}:s={size}:r={fps}:d=1",
    ]
    if audio:
        command += ["-f", "lavfi", "-i", "sine=frequency=440:duration=1"]
    command += ["-c:v", "libx264", "-pix_fmt", "yuv420p"]
    if audio:
        command += ["-c:a", "aac"]
    subprocess.run([*command, str(path)], check=True)


def probe(path: Path) -> dict:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=codec_type,width,height", "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    )
    return json.loads(result.stdout)


def frame_color(path: Path, time: float) -> tuple[int, int, int]:
    result = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", str(time), "-i", str(path),
         "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"],
        capture_output=True, check=True,
    )
    return Image.open(BytesIO(result.stdout)).convert("RGB").getpixel((160, 120))


def test_stitch_saved_and_uploaded_clips_in_order_with_audio(tmp_path):
    saved_id = "a" * 32
    saved = tmp_path / saved_id
    saved.mkdir()
    make_clip(saved / "video.mp4", "red", "320x240", 24)
    (saved / "job.json").write_text(json.dumps({
        "id": saved_id, "status": "complete", "model": "ltx-2.3-a100",
        "audio": None, "video": f"/api/jobs/{saved_id}/video",
    }))
    uploaded = tmp_path / "blue.mp4"
    make_clip(uploaded, "blue", "640x360", 12, audio=True)
    app = create_app(tmp_path)
    with TestClient(app) as client:
        listed = client.get("/api/clips")
        clip = next(clip for clip in listed.json() if clip["id"] == saved_id)
        assert clip["duration"] == pytest.approx(1.0, abs=0.05)
        assert clip["path"] == str((saved / "video.mp4").resolve())
        response = client.post(
            "/api/stitches",
            data={"clips": json.dumps([{"job": saved_id}, {"upload": 0}])},
            files=[("files", ("blue.mp4", uploaded.read_bytes(), "video/mp4"))],
        )
        assert response.status_code == 202
        job = wait_for_stitch(client, response.json()["id"])
        assert job["status"] == "complete"
        assert job["output_path"] == str((tmp_path / job["id"] / "video.mp4").resolve())
        assert client.get(job["video"]).status_code == 200
    output = tmp_path / job["id"] / "video.mp4"
    info = probe(output)
    assert 1.9 <= float(info["format"]["duration"]) <= 2.2
    assert {stream["codec_type"] for stream in info["streams"]} == {"audio", "video"}
    assert frame_color(output, 0.2)[0] > 150
    assert frame_color(output, 1.2)[2] > 150


def test_stitch_rejects_unknown_job_without_creating_output(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        response = client.post(
            "/api/stitches",
            data={"clips": json.dumps([{"job": "../outside"}, {"job": "b" * 32}])},
        )
    assert response.status_code == 422
    assert not list(tmp_path.iterdir())


def test_stitch_needs_at_least_two_clips(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        response = client.post("/api/stitches", data={"clips": json.dumps([{"upload": 0}])})
    assert response.status_code == 422
    assert not list(tmp_path.iterdir())


def test_stitch_accepts_more_than_twenty_saved_clips(tmp_path):
    order = []
    for index in range(21):
        job_id = f"{index:032x}"
        folder = tmp_path / job_id
        folder.mkdir()
        (folder / "video.mp4").write_bytes(b"clip")
        (folder / "job.json").write_text(json.dumps({"id": job_id, "status": "complete"}))
        order.append({"job": job_id})
    app = create_app(tmp_path)
    queued = []
    app.state.stitch_executor.submit = lambda fn, *args: queued.append(args)
    with TestClient(app) as client:
        response = client.post("/api/stitches", data={"clips": json.dumps(order)})
    assert response.status_code == 202
    assert len(queued[0][1]) == 21


def test_stitch_accepts_a_clip_longer_than_ten_minutes(tmp_path, monkeypatch):
    from studio.stitch import clip_info

    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: subprocess.CompletedProcess(
        args, 0, stdout=json.dumps({
            "format": {"duration": "601.0"},
            "streams": [{"codec_type": "video", "width": 3840, "height": 2160}],
        }),
    ))
    assert clip_info(tmp_path / "long.mp4")["duration"] == 601.0


def test_stitch_uses_first_clip_resolution_above_1080p(tmp_path):
    from studio.stitch import stitch_command

    paths = [tmp_path / "one.mp4", tmp_path / "two.mp4"]
    infos = [
        {"width": 3840, "height": 2160, "duration": 1, "audio": False},
        {"width": 320, "height": 240, "duration": 1, "audio": False},
    ]
    command = stitch_command(paths, infos, tmp_path / "out.mp4")
    assert "scale=3840:2160" in command[command.index("-filter_complex") + 1]


def test_stitch_can_run_longer_than_ten_minutes_without_default_timeout(tmp_path, monkeypatch):
    app_module = importlib.import_module("studio.app")
    order = []
    for index in range(2):
        job_id = f"{index:032x}"
        folder = tmp_path / job_id
        folder.mkdir()
        (folder / "video.mp4").write_bytes(b"clip")
        (folder / "job.json").write_text(json.dumps({"id": job_id, "status": "complete"}))
        order.append({"job": job_id})
    monkeypatch.setattr(app_module, "clip_info", lambda path: {
        "width": 320, "height": 240, "duration": 400, "audio": False,
    })

    def run_without_timeout(command, timeout=3600, on_output=None):
        assert timeout is None
        Path(command[-1]).write_bytes(b"long video")
        return ""

    monkeypatch.setattr(app_module, "run_command", run_without_timeout)
    app = create_app(tmp_path)
    app.state.stitch_executor.submit = lambda fn, *args: fn(*args)
    with TestClient(app) as client:
        response = client.post("/api/stitches", data={"clips": json.dumps(order)})
    assert response.status_code == 202
    assert response.json()["status"] == "complete"


def test_cut_room_page_can_be_opened_without_a_gpu(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        response = client.get("/stitch")
    assert response.status_code == 200
    assert 'id="cut-list"' in response.text
    assert 'id="source-files"' in response.text


def test_cut_room_links_usage_steps_and_api_reference(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        page = client.get("/stitch")
        guide = client.get("/docs/API.md")
    assert 'href="/docs"' in page.text
    assert 'href="/docs/API.md"' in page.text
    assert "Add two or more" in page.text
    assert guide.status_code == 200
    assert "POST /api/stitches" in guide.text
    assert "GET /api/clips" in guide.text


def test_mac_cut_room_describes_the_local_service(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        page = client.get("/stitch")
        guide = client.get("/docs/API.md")
    assert "Mac-only workspace" in page.text
    assert "A100 workspace" not in page.text
    assert "http://127.0.0.1:8000/docs" in guide.text


def test_oversize_upload_does_not_leave_partial_files(tmp_path, monkeypatch):
    monkeypatch.setattr(importlib.import_module("studio.app"), "MAX_STITCH_CLIP_BYTES", 8, raising=False)
    with TestClient(create_app(tmp_path)) as client:
        response = client.post(
            "/api/stitches",
            data={"clips": json.dumps([{"upload": 0}, {"upload": 1}])},
            files=[
                ("files", ("one.mp4", b"0123456789", "video/mp4")),
                ("files", ("two.mp4", b"0123456789", "video/mp4")),
            ],
        )
    assert response.status_code == 413
    assert not list(tmp_path.iterdir())


def test_stitch_upload_size_can_be_configured_for_this_machine(tmp_path, monkeypatch):
    monkeypatch.setenv("FRAMEFORGE_MAX_STITCH_CLIP_BYTES", "8")
    with TestClient(create_app(tmp_path)) as client:
        response = client.post(
            "/api/stitches",
            data={"clips": json.dumps([{"upload": 0}, {"upload": 1}])},
            files=[
                ("files", ("one.mp4", b"0123456789", "video/mp4")),
                ("files", ("two.mp4", b"0123456789", "video/mp4")),
            ],
        )
    assert response.status_code == 413


def test_saved_clips_show_most_recent_first(tmp_path):
    for job_id, timestamp in [("f" * 32, 1), ("a" * 32, 2)]:
        folder = tmp_path / job_id
        folder.mkdir()
        (folder / "video.mp4").write_bytes(b"video")
        metadata = folder / "job.json"
        metadata.write_text(json.dumps({
            "id": job_id, "status": "complete", "audio": None, "model": "ltx-2.3-a100",
        }))
        os.utime(metadata, (timestamp, timestamp))
    with TestClient(create_app(tmp_path)) as client:
        response = client.get("/api/clips")
    assert [item["id"] for item in response.json()] == ["a" * 32, "f" * 32]


def test_old_completed_cut_still_reports_its_file_path(tmp_path):
    job_id = "e" * 32
    folder = tmp_path / job_id
    folder.mkdir()
    (folder / "video.mp4").write_bytes(b"video")
    (folder / "job.json").write_text(json.dumps({
        "id": job_id, "status": "complete", "model": "stitched",
        "audio": None, "video": f"/api/jobs/{job_id}/video",
    }))
    with TestClient(create_app(tmp_path)) as client:
        response = client.get(f"/api/jobs/{job_id}")
    assert response.json()["output_path"] == str((folder / "video.mp4").resolve())


def test_stitch_does_not_wait_for_a_remote_render(tmp_path):
    one, two = tmp_path / "one.mp4", tmp_path / "two.mp4"
    make_clip(one, "red", "320x240", 24)
    make_clip(two, "blue", "320x240", 24)
    app = create_app(tmp_path / "jobs")
    app.state.executor.submit = lambda fn, *args: None  # Simulates an occupied render queue.
    with TestClient(app) as client:
        response = client.post(
            "/api/stitches",
            data={"clips": json.dumps([{"upload": 0}, {"upload": 1}])},
            files=[
                ("files", ("one.mp4", one.read_bytes(), "video/mp4")),
                ("files", ("two.mp4", two.read_bytes(), "video/mp4")),
            ],
        )
        job = wait_for_stitch(client, response.json()["id"])
    assert job["status"] == "complete"


def wait_for_stitch(client, job_id: str) -> dict:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] not in ("queued", "running"):
            return job
        time.sleep(0.05)
    raise AssertionError(f"Stitch {job_id} did not finish")
