"""Single-GPU job server, reachable only through the Element AI local tunnel."""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import os
from pathlib import Path
import re
from threading import Lock
from typing import Callable
from uuid import uuid4

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from PIL import Image, UnidentifiedImageError

from a100_worker.inference import render

MAX_FRAMES = 241


def cached_model_bytes() -> int:
    hub = Path(os.environ.get("HF_HUB_CACHE", str(Path(os.environ.get(
        "HF_HOME", str(Path.home() / ".cache" / "huggingface"),
    )) / "hub")))
    blobs = hub / "models--diffusers--LTX-2.3-Diffusers" / "blobs"
    if not blobs.is_dir():
        return 0
    total = 0
    for blob in blobs.iterdir():
        try:
            if blob.is_file() and not blob.is_symlink():
                total += blob.stat().st_size
        except FileNotFoundError:
            continue
    return total


def create_app(output_dir: Path | None = None, renderer: Callable | None = None) -> FastAPI:
    app = FastAPI(title="Frameforge A100 Worker")
    app.state.output_dir = Path(output_dir or os.environ.get("OUT", "output"))
    app.state.render = renderer or render
    app.state.jobs = {}
    app.state.lock = Lock()
    app.state.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="a100")

    def get_job(job_id: str) -> dict:
        if not re.fullmatch(r"[0-9a-f]{32}", job_id):
            raise HTTPException(404, "Job not found.")
        with app.state.lock:
            job = app.state.jobs.get(job_id)
            if job is None:
                raise HTTPException(404, "Job not found.")
            return dict(job)

    def report(job_id: str, message: str) -> None:
        line = message.strip()[:1000]
        if not line:
            return
        print(f"{job_id}: {line}", flush=True)
        with app.state.lock:
            job = app.state.jobs[job_id]
            job["logs"].append(line)
            if len(job["logs"]) > 100:
                del job["logs"][0]
                job["log_offset"] += 1

    def process(job_id: str, settings: dict, image: Path | None) -> None:
        folder = app.state.output_dir / job_id
        with app.state.lock:
            app.state.jobs[job_id]["status"] = "running"
        try:
            app.state.render(settings, image, folder / "video.mp4", lambda line: report(job_id, line))
            if not (folder / "video.mp4").is_file():
                raise RuntimeError("CUDA pipeline returned without creating an MP4.")
            with app.state.lock:
                app.state.jobs[job_id]["status"] = "complete"
            report(job_id, "Video is ready")
        except Exception as exc:
            with app.state.lock:
                app.state.jobs[job_id].update(status="failed", error=str(exc)[-1000:])
            report(job_id, f"Failed: {exc}")

    @app.get("/health")
    def health():
        return {"status": "listening", "backend": "ltx-2.3-cuda", "max_frames": MAX_FRAMES}

    @app.post("/jobs", status_code=202)
    async def submit(
        prompt: str = Form(...), negative_prompt: str = Form(""),
        guidance: float = Form(3), frames: int = Form(25),
        width: int = Form(512), height: int = Form(320), seed: int = Form(42),
        image: UploadFile | None = File(None),
    ):
        if not prompt.strip() or len(prompt) > 2000 or len(negative_prompt) > 1000:
            raise HTTPException(422, "Prompt or negative prompt is invalid.")
        if not 1 <= guidance <= 10 or not 0 <= seed < 2**32:
            raise HTTPException(422, "Guidance or seed is out of range.")
        if not 9 <= frames <= MAX_FRAMES or (frames - 1) % 8:
            raise HTTPException(422, f"Frames must be 8n + 1, between 9 and {MAX_FRAMES}.")
        if width % 32 or height % 32 or min(width, height) < 256 or width * height > 704 * 480:
            raise HTTPException(422, "Resolution must be multiples of 32, no larger than 704x480.")
        image_data = None
        suffix = None
        if image:
            suffix = Path(image.filename or "").suffix.lower()
            if suffix not in {".png", ".jpg", ".jpeg", ".webp"}:
                raise HTTPException(422, "Reference image must be PNG, JPEG, or WebP.")
            image_data = await image.read(12 * 1024 * 1024 + 1)
            if not image_data or len(image_data) > 12 * 1024 * 1024:
                raise HTTPException(422, "Reference image must be under 12 MB.")
            try:
                with Image.open(BytesIO(image_data)) as source:
                    source.verify()
            except (UnidentifiedImageError, OSError) as exc:
                raise HTTPException(422, "Invalid reference image.") from exc
        job_id = uuid4().hex
        folder = app.state.output_dir / job_id
        folder.mkdir(parents=True, exist_ok=True)
        reference = folder / f"image{suffix}" if image_data else None
        if reference:
            reference.write_bytes(image_data)
        settings = {
            "prompt": prompt.strip(), "negative_prompt": negative_prompt.strip(),
            "guidance": guidance, "frames": frames, "width": width, "height": height, "seed": seed,
        }
        with app.state.lock:
            app.state.jobs[job_id] = {
                "id": job_id, "status": "queued", "error": None,
                "logs": [], "log_offset": 0,
            }
        report(job_id, "Queued on A100")
        app.state.executor.submit(process, job_id, settings, reference)
        return get_job(job_id)

    @app.get("/jobs/{job_id}")
    def status(job_id: str):
        job = get_job(job_id)
        if job["status"] in ("queued", "running"):
            job["download"] = {"cached_bytes": cached_model_bytes(), "estimated_bytes": 101_200_000_000}
        return job

    @app.get("/jobs/{job_id}/video")
    def video(job_id: str):
        job = get_job(job_id)
        if job["status"] != "complete":
            raise HTTPException(404, "Video is not ready.")
        return FileResponse(app.state.output_dir / job_id / "video.mp4", media_type="video/mp4")

    return app


app = create_app()
