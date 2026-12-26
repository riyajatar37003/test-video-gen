"""Commands and validation for local MLX video and speech inference."""

import codecs
from dataclasses import dataclass
import os
from pathlib import Path
import selectors
import subprocess
import time
from typing import Callable


ONE_STAGE_FILES = (
    "config.json", "embedded_config.json", "split_model.json", "quantize_config.json",
    "transformer-dev.safetensors", "connector.safetensors",
    "vae_encoder.safetensors", "vae_decoder.safetensors",
    "audio_vae.safetensors", "vocoder.safetensors",
)
A100_MODEL = "ltx-2.3-a100"
A100_MAX_FRAMES = 241
VIDEO_MODELS = {
    "ltx-2.3-q4": {
        "repo": "dgrauet/ltx-2.3-mlx-q4",
        "label": "LTX-2.3 q4",
        "memory": "16 GB+ (recommended for 24 GB)",
        "download": "~20 GB one-stage weights + ~8 GB Gemma text encoder",
    },
    "ltx-2.3-q8": {
        "repo": "dgrauet/ltx-2.3-mlx-q8",
        "label": "LTX-2.3 q8",
        "memory": "24 GB with low-RAM streaming; 32 GB+ preferred",
        "download": "~29 GB one-stage weights + ~8 GB Gemma text encoder",
    },
    A100_MODEL: {
        "repo": "diffusers/LTX-2.3-Diffusers",
        "label": "LTX-2.3 / A100 (experimental)",
        "memory": "A100 80 GB with CPU offload",
        "download": "CUDA weights cached on the Element AI data volume",
    },
}
VOICE_MODEL = "mlx-community/csm-1b"
DEFAULT_VOICE_PROMPT_FILE = "prompts/conversational_a.wav"
# Match MLX Audio's preset transcript to the public prompt instead of its gated upstream copy.
DEFAULT_VOICE_PROMPT_TEXT = (
    "like revising for an exam I'd have to try and like keep up the momentum because I'd "
    "start really early I'd be like okay I'm gonna start revising now and then like "
    "you're revising for ages and then I just like start losing steam I didn't do that "
    "for the exam we had recently to be fair that was a more of a last minute scenario "
    "but like yeah I'm trying to like yeah I noticed this yesterday that like Mondays I "
    "sort of start the day with this not like a panic but like a"
)
LIPDUB_LORA_REPO = "Lightricks/LTX-2.3-22b-IC-LoRA-DubIt"
LIPDUB_LORA_FILE = "ltx-2.3-22b-ic-lora-dubit-0.9.safetensors"
LIPDUB_FILES = (
    "transformer-distilled-1.1.safetensors",
    "spatial_upscaler_x2_v1_1.safetensors",
    "spatial_upscaler_x2_v1_1_config.json",
)


def model_files() -> tuple[str, ...]:
    return ONE_STAGE_FILES


def model_download_command(model: str, runtime: Path) -> list[str]:
    if model not in VIDEO_MODELS or model == A100_MODEL:
        raise ValueError("Unsupported model.")
    return [
        "uv", "run", "--project", str(runtime), "--python", "cpython-3.12-macos-aarch64",
        "--no-sync", "python", str(Path(__file__).with_name("download_model.py")),
        "--repo", VIDEO_MODELS[model]["repo"],
        "--destination", str(runtime.parent / "models" / model),
        "--files", *ONE_STAGE_FILES,
    ]


def lipdub_download_command(model: str, runtime: Path) -> list[str]:
    if model not in VIDEO_MODELS or model == A100_MODEL:
        raise ValueError("Unsupported model.")
    destination = runtime.parent / "models" / model
    if not destination.is_dir():
        raise ValueError("Download the video model before lip sync weights.")
    return [
        "uv", "run", "--project", str(runtime), "--python", "cpython-3.12-macos-aarch64",
        "--no-sync", "python", str(Path(__file__).with_name("download_model.py")),
        "--repo", VIDEO_MODELS[model]["repo"],
        "--destination", str(destination), "--revision", destination.resolve().name,
        "--files", *LIPDUB_FILES,
    ]


def lipdub_lora_download_command(runtime: Path) -> list[str]:
    return [
        "uv", "run", "--project", str(runtime), "--python", "cpython-3.12-macos-aarch64",
        "--no-sync", "python", str(Path(__file__).with_name("download_model.py")),
        "--repo", LIPDUB_LORA_REPO,
        "--destination", str(runtime.parent / "models" / "lipdub-lora"),
        "--files", LIPDUB_LORA_FILE,
    ]


@dataclass
class RenderRequest:
    prompt: str
    negative_prompt: str
    guidance: float
    model: str
    frames: int
    width: int
    height: int
    seed: int
    image: Path | None = None

    def validate(self) -> None:
        if not self.prompt.strip() or len(self.prompt) > 2000:
            raise ValueError("Prompt must contain 1-2000 characters.")
        if len(self.negative_prompt) > 1000:
            raise ValueError("Negative prompt is too long (max 1000 characters).")
        if self.model not in VIDEO_MODELS:
            raise ValueError("Unsupported model.")
        if not 1 <= self.guidance <= 10:
            raise ValueError("Guidance must be between 1 and 10.")
        max_frames = A100_MAX_FRAMES if self.model == A100_MODEL else 97
        if not 9 <= self.frames <= max_frames or (self.frames - 1) % 8:
            raise ValueError(f"Frames must be 8n + 1, between 9 and {max_frames}.")
        if not (256 <= self.width <= 1024 and 256 <= self.height <= 768):
            raise ValueError("Resolution is out of supported bounds.")
        if self.width % 32 or self.height % 32:
            raise ValueError("Width and height must be divisible by 32.")
        if self.width * self.height > 704 * 480:
            raise ValueError("For the 24 GB preset use 704x480 or fewer pixels.")
        if not 0 <= self.seed <= 2**32 - 1:
            raise ValueError("Seed must be between 0 and 4294967295.")


def video_command(request: RenderRequest, output: Path, runtime: Path) -> list[str]:
    request.validate()
    if request.model == A100_MODEL:
        raise ValueError("Use the A100 video command for CUDA generation.")
    command = [
        "uv", "run", "--project", str(runtime), "--python", "cpython-3.12-macos-aarch64",
        "--no-sync", "ltx-2-mlx",
        "generate", "--model", str(runtime.parent / "models" / request.model),
        "--prompt", request.prompt, "--one-stage",
        "--negative-prompt", request.negative_prompt,
        "--cfg-scale", str(request.guidance), "--low-ram",
        "--height", str(request.height), "--width", str(request.width),
        "--frames", str(request.frames), "--frame-rate", "24",
        "--seed", str(request.seed), "--output", str(output),
    ]
    if request.image:
        command.extend(["--image", str(request.image)])
    return command


def a100_video_command(request: RenderRequest, output: Path, python: str, url: str) -> list[str]:
    request.validate()
    if request.model != A100_MODEL:
        raise ValueError("Select the A100 model for remote generation.")
    command = [
        python, "-m", "studio.remote_video",
        "--url", url, "--prompt", request.prompt,
        "--negative-prompt", request.negative_prompt,
        "--guidance", str(request.guidance), "--frames", str(request.frames),
        "--width", str(request.width), "--height", str(request.height),
        "--seed", str(request.seed), "--output", str(output),
    ]
    if request.image:
        command.extend(["--image", str(request.image)])
    return command


def voice_command(text: str, reference: Path, reference_text: str, output_dir: Path, python: str) -> list[str]:
    return [
        python, "-m", "mlx_audio.tts.generate",
        "--model", VOICE_MODEL, "--text", text,
        "--ref_audio", str(reference), "--ref_text", reference_text,
        "--output_path", str(output_dir), "--file_prefix", "narration",
        "--join_audio",
    ]


def lipdub_command(
    prompt: str, reference: Path, output: Path, runtime: Path,
    model: str, width: int, height: int, seed: int,
) -> list[str]:
    if model not in VIDEO_MODELS:
        raise ValueError("Unsupported model.")
    return [
        "uv", "run", "--project", str(runtime), "--python", "cpython-3.12-macos-aarch64",
        "--no-sync", "ltx-2-mlx", "lipdub",
        "--model", str(runtime.parent / "models" / model),
        "--prompt", prompt, "--reference-video", str(reference),
        "--lora", str(runtime.parent / "models" / "lipdub-lora" / LIPDUB_LORA_FILE), "1.0",
        "--width", str(width), "--height", str(height), "--seed", str(seed),
        "--low-ram", "--output", str(output),
    ]


def mux_command(video: Path, audio: Path, output: Path) -> list[str]:
    return [
        "ffmpeg", "-y", "-i", str(video), "-i", str(audio),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "copy", "-c:a", "aac", "-af", "apad",
        "-shortest", "-movflags", "+faststart", str(output),
    ]


def run_command(
    command: list[str], timeout: int = 3600,
    on_output: Callable[[str], None] | None = None,
) -> str:
    try:
        if on_output is None:
            result = subprocess.run(
                command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, errors="replace", timeout=timeout, check=False,
            )
            output, returncode = result.stdout[-3000:], result.returncode
        else:
            process = subprocess.Popen(
                command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                env={**os.environ, "PYTHONUNBUFFERED": "1"},
            )
            output, pending = "", ""
            decoder = codecs.getincrementaldecoder("utf-8")("replace")
            deadline = time.monotonic() + timeout
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ)
                try:
                    while True:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            raise subprocess.TimeoutExpired(command, timeout)
                        if not selector.select(min(remaining, 0.5)):
                            continue
                        chunk = os.read(process.stdout.fileno(), 8192)
                        if not chunk:
                            break
                        pending += decoder.decode(chunk)
                        lines = pending.replace("\r", "\n").split("\n")
                        pending = lines.pop()
                        for line in lines:
                            if line.strip():
                                output = (output + line + "\n")[-3000:]
                                on_output(line)
                    pending += decoder.decode(b"", final=True)
                    if pending.strip():
                        output = (output + pending)[-3000:]
                        on_output(pending)
                    returncode = process.wait(timeout=max(0, deadline - time.monotonic()))
                except BaseException:
                    process.kill()
                    process.wait()
                    raise
                finally:
                    process.stdout.close()
    except FileNotFoundError as exc:
        raise RuntimeError(f"Missing executable: {command[0]}. See README setup instructions.") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"Generation timed out after {timeout} seconds.") from exc
    if returncode:
        raise RuntimeError(f"Command failed ({returncode}):\n{output}")
    return output
