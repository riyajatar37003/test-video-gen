"""Small local-only UI and serialized inference job server."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from io import BytesIO
from pathlib import Path
from threading import Lock
from uuid import uuid4
import importlib.util
import json
import os
import re
import shutil
import sys

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from PIL import Image, UnidentifiedImageError

from studio.download_model import download_snapshot
from studio.pipeline import (
    A100_MODEL, DEFAULT_VOICE_PROMPT_FILE, DEFAULT_VOICE_PROMPT_TEXT, LIPDUB_FILES, LIPDUB_LORA_FILE,
    LIPDUB_LORA_REPO, RenderRequest, VIDEO_MODELS, VOICE_MODEL,
    a100_video_command, lipdub_command, lipdub_download_command, lipdub_lora_download_command,
    model_download_command, mux_command, run_command, video_command, voice_command,
)
from studio.stitch import clip_info, stitch_command

ROOT = Path(__file__).resolve().parent.parent
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
AUDIO_SUFFIXES = {".wav", ".mp3", ".m4a", ".flac"}
MAX_STITCH_CLIP_BYTES = 500 * 1024 * 1024
MAX_STITCH_UPLOAD_BYTES = 2 * 1024 * 1024 * 1024


def cached_model_bytes(repo: str) -> int:
    hub = Path(os.environ.get("HF_HUB_CACHE", str(Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface")) / "hub")))
    blobs = hub / f"models--{repo.replace('/', '--')}" / "blobs"
    if not blobs.is_dir():
        return 0
    total = 0
    for blob in blobs.iterdir():
        try:
            if blob.is_file() and not blob.is_symlink():
                total += blob.stat().st_size
        except FileNotFoundError:
            continue  # A completed download can rename its blob during this scan.
    return total


async def save_upload(upload: UploadFile, folder: Path, kind: str) -> Path:
    suffix = Path(upload.filename or "").suffix.lower()
    allowed = IMAGE_SUFFIXES if kind == "image" else AUDIO_SUFFIXES
    if suffix not in allowed:
        raise HTTPException(422, f"Unsupported {kind} format. Use {', '.join(sorted(allowed))}.")
    max_size = 12 * 1024 * 1024 if kind == "image" else 20 * 1024 * 1024
    data = await upload.read(max_size + 1)
    if not data or len(data) > max_size:
        raise HTTPException(422, f"{kind.capitalize()} must be nonempty and under {max_size // 1024 // 1024} MB.")
    if kind == "image":
        try:
            with Image.open(BytesIO(data)) as img:
                img.verify()
        except (UnidentifiedImageError, OSError) as exc:
            raise HTTPException(422, "Invalid reference image.") from exc
    path = folder / f"{kind}{suffix}"
    path.write_bytes(data)
    return path


def create_app(data_dir: Path | None = None) -> FastAPI:
    app = FastAPI(title="Frameforge Local")
    app.state.data_dir = Path(data_dir or ROOT / ".data")
    app.state.jobs = {}
    app.state.lock = Lock()
    app.state.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="render")
    app.state.stitch_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="stitch")
    app.state.max_stitch_clip_bytes = int(os.environ.get("FRAMEFORGE_MAX_STITCH_CLIP_BYTES", MAX_STITCH_CLIP_BYTES))
    app.state.max_stitch_upload_bytes = int(os.environ.get("FRAMEFORGE_MAX_STITCH_UPLOAD_BYTES", MAX_STITCH_UPLOAD_BYTES))

    def append_log(job_id: str, line: str) -> None:
        cleaned = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", line).strip()
        if not cleaned:
            return
        entry = f"[{datetime.now().strftime('%H:%M:%S')}] {cleaned[:1000]}"
        with app.state.lock:
            lines = app.state.jobs[job_id]["logs"]
            lines.append(entry)
            del lines[:-100]
        try:
            with (app.state.data_dir / job_id / "render.log").open("a") as log:
                log.write(entry + "\n")
        except OSError:
            pass  # A log write failure must not abort an otherwise healthy render.

    def update(job_id: str, **changes) -> None:
        with app.state.lock:
            app.state.jobs[job_id].update(changes)
        if "stage" in changes:
            append_log(job_id, f"Stage: {changes['stage']}")
        if changes.get("error"):
            append_log(job_id, f"Error: {changes['error']}")
        if changes.get("status") == "complete":
            with app.state.lock:
                completed = dict(app.state.jobs[job_id])
            destination = app.state.data_dir / job_id / "job.json"
            temporary = destination.with_suffix(".tmp")
            try:
                temporary.write_text(json.dumps(completed))
                os.replace(temporary, destination)
            except OSError:
                append_log(job_id, "Could not save completed job status to disk.")

    def find_job(job_id: str) -> dict:
        with app.state.lock:
            job = app.state.jobs.get(job_id)
            if job is not None:
                return dict(job)
        if not re.fullmatch(r"[0-9a-f]{32}", job_id):
            raise HTTPException(404, "Job not found.")
        try:
            job = json.loads((app.state.data_dir / job_id / "job.json").read_text())
        except (OSError, ValueError):
            raise HTTPException(404, "Job not found.") from None
        if job.get("id") != job_id or job.get("status") != "complete":
            raise HTTPException(404, "Job not found.")
        return job

    def process(
        job_id: str, request: RenderRequest, script: str, reference: Path | None,
        transcript: str, lip_sync: bool,
    ) -> None:
        folder = app.state.data_dir / job_id
        def run_logged(command: list[str], timeout: int | None = 3600) -> str:
            return run_command(command, timeout=timeout, on_output=lambda line: append_log(job_id, line))

        try:
            configured_timeout = os.environ.get("FRAMEFORGE_RENDER_TIMEOUT_SECONDS")
            render_timeout = int(configured_timeout) if configured_timeout else None
            if render_timeout is not None and render_timeout <= 0:
                raise ValueError("FRAMEFORGE_RENDER_TIMEOUT_SECONDS must be positive.")
            runtime = Path(os.environ.get("VIDEO_RUNTIME", str(ROOT / ".runtime" / "ltx-2-mlx")))
            remote = request.model == A100_MODEL
            if not remote and not (runtime / ".venv").is_dir():
                raise RuntimeError("Video runtime not installed. Run ./scripts/install-video.sh first.")
            if script and importlib.util.find_spec("mlx_audio") is None:
                raise RuntimeError(
                    "Voice runtime not installed. Run uv sync --python cpython-3.12-macos-aarch64 --extra voice."
                )
            if not remote:
                model_dir = runtime.parent / "models" / request.model
                if not model_dir.is_dir():
                    update(job_id, status="running", stage="Downloading model weights")
                    run_logged(model_download_command(request.model, runtime), timeout=7200)
            if lip_sync and not remote:
                if not (runtime.parent / "models" / "lipdub-lora" / LIPDUB_LORA_FILE).is_file():
                    update(job_id, status="running", stage="Downloading LipDub LoRA (license required)")
                    try:
                        run_logged(lipdub_lora_download_command(runtime), timeout=7200)
                    except RuntimeError as exc:
                        if "GatedRepoError" in str(exc) or "403" in str(exc) or "401" in str(exc):
                            raise RuntimeError(
                                "LipDub LoRA is gated: accept its license at "
                                "https://huggingface.co/Lightricks/LTX-2.3-22b-IC-LoRA-DubIt "
                                "and sign in with `hf auth login`, then start a new render."
                            ) from exc
                        raise
                if not all((model_dir / filename).is_file() for filename in LIPDUB_FILES):
                    update(job_id, status="running", stage="Downloading lip sync weights")
                    run_logged(lipdub_download_command(request.model, runtime), timeout=7200)
            update(job_id, status="running", stage="Generating video on A100" if remote else "Generating video")
            video = folder / "video.mp4"
            if remote:
                run_logged(a100_video_command(
                    request, video, sys.executable, os.environ["FRAMEFORGE_A100_URL"],
                ), timeout=render_timeout)
            else:
                run_logged(video_command(request, video, runtime), timeout=render_timeout)
            if not video.is_file():
                raise RuntimeError("Video engine returned without creating an MP4.")
            final = video
            if script:
                if reference:
                    update(job_id, stage="Cloning voice from reference")
                    speech_reference = folder / "reference.wav"
                    run_logged([
                        "ffmpeg", "-y", "-i", str(reference), "-vn", "-ac", "1",
                        "-ar", "24000", str(speech_reference),
                    ], timeout=120)
                    speech_transcript = transcript
                else:
                    update(job_id, stage="Preparing default voice")
                    speech_reference = download_snapshot(
                        VOICE_MODEL, [DEFAULT_VOICE_PROMPT_FILE],
                    ) / DEFAULT_VOICE_PROMPT_FILE
                    speech_transcript = DEFAULT_VOICE_PROMPT_TEXT
                    update(job_id, stage="Generating speech with default voice")
                run_logged(voice_command(
                    script, speech_reference, speech_transcript, folder, sys.executable,
                ), timeout=1200)
                clips = sorted(folder.glob("narration*.wav"))
                if not clips:
                    raise RuntimeError("Speech engine returned without creating a WAV file.")
                final = folder / "final.mp4"
                if lip_sync:
                    update(job_id, stage="Preparing lip sync reference")
                    dubbed_reference = folder / "dub-reference.mp4"
                    run_logged(mux_command(video, clips[-1], dubbed_reference), timeout=120)
                    update(job_id, stage="Lip-syncing video")
                    lipdub_video = folder / "lipdub.mp4"
                    run_logged(lipdub_command(
                        request.prompt, dubbed_reference, lipdub_video, runtime,
                        request.model, request.width, request.height, request.seed,
                    ), timeout=7200)
                    if not lipdub_video.is_file():
                        raise RuntimeError("LipDub returned without creating an MP4.")
                    update(job_id, stage="Adding original narration")
                    run_logged(mux_command(lipdub_video, clips[-1], final), timeout=120)
                else:
                    update(job_id, stage="Adding narration")
                    run_logged(mux_command(video, clips[-1], final), timeout=120)
            update(job_id, status="complete", stage="Ready", video=f"/api/jobs/{job_id}/video",
                   audio=f"/api/jobs/{job_id}/audio" if script else None)
        except Exception as exc:
            update(job_id, status="failed", stage="Failed", error=str(exc)[-3000:])

    def process_stitch(job_id: str, paths: list[Path]) -> None:
        folder = app.state.data_dir / job_id
        try:
            update(job_id, status="running", stage="Checking clips")
            infos = [clip_info(path) for path in paths]
            command = stitch_command(paths, infos, folder / "video.tmp.mp4")
            update(job_id, stage="Stitching clips on this Mac")
            run_command(command, timeout=None, on_output=lambda line: append_log(job_id, line))
            os.replace(folder / "video.tmp.mp4", folder / "video.mp4")
            update(job_id, status="complete", stage="Ready",
                   video=f"/api/jobs/{job_id}/video", audio=None,
                   output_path=str((folder / "video.mp4").resolve()))
        except Exception as exc:
            update(job_id, status="failed", stage="Failed", error=str(exc)[-1000:])

    @app.get("/")
    def index():
        return FileResponse(ROOT / "static" / "index.html")

    @app.get("/stitch")
    def stitch_page():
        return FileResponse(ROOT / "static" / "stitch.html")

    @app.get("/docs/A100.md", include_in_schema=False)
    def a100_guide():
        return FileResponse(ROOT / "docs" / "A100.md", media_type="text/markdown")

    @app.get("/docs/STITCHING.md", include_in_schema=False)
    def stitching_guide():
        return FileResponse(ROOT / "docs" / "STITCHING.md", media_type="text/markdown")

    @app.get("/docs/API.md", include_in_schema=False)
    def api_guide():
        return FileResponse(ROOT / "docs" / "API.md", media_type="text/markdown")

    @app.get("/static/{filename}")
    def static(filename: str):
        if filename not in {"app.js", "stitch.js", "style.css"}:
            raise HTTPException(404)
        return FileResponse(ROOT / "static" / filename, headers={"Cache-Control": "no-store"})

    @app.get("/api/models")
    def models():
        return {
            "video": VIDEO_MODELS,
            "voice": {"csm-1b": {"repo": VOICE_MODEL, "reference": "optional; 5-15 seconds of clean speech for cloning"}},
            "lip_sync": {"dub-it": {"repo": LIPDUB_LORA_REPO, "gated": True, "experimental": True}},
        }

    @app.get("/api/clips")
    def clips():
        available = []
        for metadata in sorted(
            app.state.data_dir.glob("*/job.json"), key=lambda path: path.stat().st_mtime, reverse=True,
        ):
            job_id = metadata.parent.name
            try:
                job = find_job(job_id)
            except HTTPException:
                continue
            video = metadata.parent / ("final.mp4" if job.get("audio") else "video.mp4")
            if video.is_file():
                try:
                    duration = clip_info(video)["duration"]
                except (ValueError, OSError):
                    duration = None
                available.append({
                    "id": job_id, "model": job.get("model", "video"),
                    "video": f"/api/jobs/{job_id}/video", "duration": duration,
                    "path": str(video.resolve()),
                })
        return available[:100]

    @app.post("/api/stitches", status_code=202)
    async def submit_stitch(clips: str = Form(...), files: list[UploadFile] | None = File(None)):
        uploads = files or []
        try:
            order = json.loads(clips)
        except (ValueError, TypeError):
            raise HTTPException(422, "Clip order must be a JSON list.") from None
        if not isinstance(order, list) or len(order) < 2:
            raise HTTPException(422, "Choose at least two clips.")
        resolved: list[Path | int] = []
        for item in order:
            if not isinstance(item, dict) or len(item) != 1:
                raise HTTPException(422, "Each clip must refer to a saved job or upload.")
            if "job" in item and isinstance(item["job"], str):
                try:
                    job = find_job(item["job"])
                except HTTPException:
                    raise HTTPException(422, "Choose a completed Frameforge job.") from None
                path = app.state.data_dir / job["id"] / ("final.mp4" if job.get("audio") else "video.mp4")
                if not path.is_file():
                    raise HTTPException(422, "A saved job's video is missing.")
                resolved.append(path)
            elif "upload" in item and type(item["upload"]) is int and 0 <= item["upload"] < len(uploads):
                resolved.append(item["upload"])
            else:
                raise HTTPException(422, "Each clip must refer to a saved job or upload.")
        if any(Path(upload.filename or "").suffix.lower() not in {".mp4", ".mov"} for upload in uploads):
            raise HTTPException(422, "Upload MP4 or MOV clips only.")
        job_id = uuid4().hex
        folder = app.state.data_dir / job_id
        (folder / "sources").mkdir(parents=True)
        uploaded_paths = []
        total_bytes = 0
        try:
            for index, upload in enumerate(uploads):
                path = folder / "sources" / f"{index}{Path(upload.filename or '').suffix.lower()}"
                size = 0
                with path.open("wb") as destination:
                    while chunk := await upload.read(1024 * 1024):
                        size += len(chunk)
                        total_bytes += len(chunk)
                        if size > app.state.max_stitch_clip_bytes or total_bytes > app.state.max_stitch_upload_bytes:
                            raise HTTPException(413, "Uploaded clips exceed this server's configured size limit.")
                        destination.write(chunk)
                if not size:
                    raise HTTPException(422, "Uploaded clips must not be empty.")
                uploaded_paths.append(path)
        except Exception:
            shutil.rmtree(folder)
            raise
        paths = [uploaded_paths[source] if isinstance(source, int) else source for source in resolved]
        with app.state.lock:
            app.state.jobs[job_id] = {
                "id": job_id, "status": "queued", "stage": "Waiting to stitch",
                "model": "stitched", "lip_sync": False, "voice_mode": "none",
                "error": None, "logs": [], "audio": None,
            }
        append_log(job_id, "Queued / Waiting to stitch")
        app.state.stitch_executor.submit(process_stitch, job_id, paths)
        return app.state.jobs[job_id]

    @app.post("/api/jobs", status_code=202)
    async def submit(
        prompt: str = Form(...), negative_prompt: str = Form("blurry, distorted, watermark, text"),
        guidance: float = Form(3.0), model: str = Form("ltx-2.3-q4"),
        frames: int = Form(49), width: int = Form(704), height: int = Form(480),
        seed: int = Form(42), script: str = Form(""), reference_text: str = Form(""),
        lip_sync: bool = Form(False),
        consent: bool = Form(False), image: UploadFile | None = File(None),
        voice: UploadFile | None = File(None),
    ):
        request = RenderRequest(prompt.strip(), negative_prompt.strip(), guidance, model, frames, width, height, seed)
        try:
            request.validate()
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if model == A100_MODEL:
            if not os.environ.get("FRAMEFORGE_A100_URL"):
                raise HTTPException(422, "Start the A100 tunnel and set FRAMEFORGE_A100_URL first.")
            if lip_sync:
                raise HTTPException(422, "Lip-sync is not available with the A100 video-only backend.")
        if len(script) > 1000 or len(reference_text) > 500:
            raise HTTPException(422, "Script or reference transcript is too long.")
        if lip_sync and not script.strip():
            raise HTTPException(422, "Lip sync requires words to speak.")
        if voice and not reference_text.strip():
            raise HTTPException(422, "Provide the transcript of the uploaded voice sample.")
        if reference_text.strip() and voice is None:
            raise HTTPException(422, "Upload a voice sample for its transcript, or leave the transcript empty.")
        if voice and not script.strip():
            raise HTTPException(422, "Provide a narration script when uploading a voice reference.")
        if voice and not consent:
            raise HTTPException(422, "Confirm that you have permission to clone this voice.")
        job_id = uuid4().hex
        folder = app.state.data_dir / job_id
        folder.mkdir(parents=True, exist_ok=True)
        request.image = await save_upload(image, folder, "image") if image else None
        reference = await save_upload(voice, folder, "voice") if voice else None
        with app.state.lock:
            app.state.jobs[job_id] = {
                "id": job_id, "status": "queued", "stage": "Waiting for GPU",
                "model": model, "lip_sync": lip_sync,
                "voice_mode": "cloned" if reference else "default" if script.strip() else "none",
                "error": None, "logs": [],
            }
        append_log(job_id, "Queued / Waiting for GPU")
        app.state.executor.submit(process, job_id, request, script.strip(), reference, reference_text.strip(), lip_sync)
        return app.state.jobs[job_id]

    @app.get("/api/jobs/{job_id}")
    def status(job_id: str):
        result = find_job(job_id)
        if result["status"] == "complete":
            filename = "final.mp4" if result.get("audio") else "video.mp4"
            result["output_path"] = str((app.state.data_dir / job_id / filename).resolve())
        if result.get("model") == A100_MODEL:
            result["download"] = None
            return result
        if result["status"] in ("queued", "running") and result.get("model") in VIDEO_MODELS:
            result["download"] = {
                "video_cached_bytes": cached_model_bytes(VIDEO_MODELS[result["model"]]["repo"]),
                "video_estimated_bytes": 19_500_000_000 if result["model"] == "ltx-2.3-q4" else 28_800_000_000,
                "text_cached_bytes": cached_model_bytes("mlx-community/gemma-3-12b-it-4bit"),
                "text_estimated_bytes": 8_000_000_000,
            }
        return result

    @app.get("/api/jobs/{job_id}/video")
    def result_video(job_id: str):
        job = find_job(job_id)
        if job["status"] != "complete":
            raise HTTPException(404, "Video not ready.")
        folder = app.state.data_dir / job_id
        final = folder / ("final.mp4" if job["audio"] else "video.mp4")
        return FileResponse(final, media_type="video/mp4", filename="frameforge.mp4")

    @app.get("/api/jobs/{job_id}/audio")
    def result_audio(job_id: str):
        job = find_job(job_id)
        if job["status"] != "complete" or not job["audio"]:
            raise HTTPException(404, "Audio not ready.")
        clips = sorted((app.state.data_dir / job_id).glob("narration*.wav"))
        return FileResponse(clips[-1], media_type="audio/wav", filename="narration.wav")

    return app


app = create_app()
