"""Submit video to the local Element AI tunnel and copy its MP4 back."""

import argparse
from contextlib import ExitStack
import mimetypes
from pathlib import Path
import time
from urllib.parse import urlsplit

import httpx


def generate(
    url: str, prompt: str, negative_prompt: str, guidance: float,
    frames: int, width: int, height: int, seed: int, output: Path,
    image: Path | None = None, client: httpx.Client | None = None,
    poll_interval: float = 2, resume_job_id: str | None = None,
) -> None:
    endpoint = urlsplit(url)
    if endpoint.scheme != "http" or endpoint.hostname not in {"127.0.0.1", "localhost"} or endpoint.username:
        raise ValueError("A100 URL must be a local Element AI tunnel (http://127.0.0.1:<port>).")
    base = url.rstrip("/")
    with ExitStack() as stack:
        if client is None:
            client = stack.enter_context(httpx.Client(timeout=30))
        try:
            if resume_job_id:
                job_id = resume_job_id
                print(f"Reattaching to A100 job {job_id}", flush=True)
            else:
                old_resolution = (
                    min(width, height) < 256 or width > 1024 or height > 768
                    or width * height > 704 * 480
                )
                if frames > 97 or old_resolution:
                    health = client.get(f"{base}/health")
                    health.raise_for_status()
                    capabilities = health.json()
                    supported = capabilities.get("max_frames", 97)
                    if supported is not None and (not isinstance(supported, int) or frames > supported):
                        raise RuntimeError(
                            f"A100 worker supports only {supported} frames; start a new A100 worker "
                            "with bash scripts/start-a100.sh and reconnect its tunnel."
                        )
                    if old_resolution and not capabilities.get("custom_resolution"):
                        raise RuntimeError(
                            "A100 worker still enforces the old resolution preset; start a new A100 worker "
                            "with bash scripts/start-a100.sh and reconnect its tunnel."
                        )
                form = {
                    "prompt": prompt, "negative_prompt": negative_prompt,
                    "guidance": str(guidance), "frames": str(frames),
                    "width": str(width), "height": str(height), "seed": str(seed),
                }
                files = None
                if image:
                    image_file = stack.enter_context(image.open("rb"))
                    files = {"image": (image.name, image_file, mimetypes.guess_type(image.name)[0])}
                response = client.post(f"{base}/jobs", data=form, files=files)
                response.raise_for_status()
                job_id = response.json()["id"]
                print(f"A100 job {job_id} submitted", flush=True)
            last_line = 0
            last_cache = -100_000_000
            while True:
                try:
                    response = client.get(f"{base}/jobs/{job_id}")
                except httpx.TimeoutException:
                    print("A100 status is busy; retrying the same job", flush=True)
                    time.sleep(poll_interval)
                    continue
                response.raise_for_status()
                job = response.json()
                offset = job.get("log_offset", 0)
                for index, line in enumerate(job.get("logs", []), start=offset):
                    if index >= last_line:
                        print(line, flush=True)
                last_line = max(last_line, offset + len(job.get("logs", [])))
                download = job.get("download")
                if download and download["cached_bytes"] - last_cache >= 100_000_000:
                    print(
                        f"A100 model cache {download['cached_bytes'] / 1e9:.1f} / "
                        f"~{download['estimated_bytes'] / 1e9:.1f} GB",
                        flush=True,
                    )
                    last_cache = download["cached_bytes"]
                if job["status"] == "failed":
                    raise RuntimeError(f"A100 job failed: {job.get('error') or 'see remote log'}")
                if job["status"] == "complete":
                    break
                time.sleep(poll_interval)
            partial = output.with_suffix(output.suffix + ".part")
            with client.stream("GET", f"{base}/jobs/{job_id}/video", timeout=120) as video:
                video.raise_for_status()
                with partial.open("wb") as saved:
                    for chunk in video.iter_bytes():
                        saved.write(chunk)
            partial.replace(output)
        except httpx.HTTPError as exc:
            raise RuntimeError(f"A100 connection failed: {exc}") from exc


def main() -> None:
    parser = argparse.ArgumentParser(description="Render video on a tunneled A100 GPU")
    parser.add_argument("--url", required=True)
    parser.add_argument("--prompt", default="")
    parser.add_argument("--negative-prompt", default="")
    parser.add_argument("--guidance", type=float, default=3)
    parser.add_argument("--frames", type=int, default=25)
    parser.add_argument("--width", type=int, default=512)
    parser.add_argument("--height", type=int, default=320)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--image", type=Path)
    parser.add_argument("--resume-job-id")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if not args.resume_job_id and not args.prompt:
        parser.error("--prompt is required to submit a new render.")
    generate(args.url, args.prompt, args.negative_prompt, args.guidance,
             args.frames, args.width, args.height, args.seed, args.output, args.image,
             resume_job_id=args.resume_job_id)


if __name__ == "__main__":
    main()
