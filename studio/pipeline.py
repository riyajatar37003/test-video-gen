"""Commands and validation for local MLX video and speech inference."""

from dataclasses import dataclass
from pathlib import Path
import subprocess


ONE_STAGE_FILES = (
    "config.json", "embedded_config.json", "split_model.json", "quantize_config.json",
    "transformer-dev.safetensors", "connector.safetensors",
    "vae_encoder.safetensors", "vae_decoder.safetensors",
    "audio_vae.safetensors", "vocoder.safetensors",
)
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
}
VOICE_MODEL = "mlx-community/csm-1b"


def model_files() -> tuple[str, ...]:
    return ONE_STAGE_FILES


def model_download_command(model: str, runtime: Path) -> list[str]:
    if model not in VIDEO_MODELS:
        raise ValueError("Unsupported model.")
    return [
        "uv", "run", "--project", str(runtime), "--python", "cpython-3.12-macos-aarch64",
        "--no-sync", "python", str(Path(__file__).with_name("download_model.py")),
        "--repo", VIDEO_MODELS[model]["repo"],
        "--destination", str(runtime.parent / "models" / model),
        "--files", *ONE_STAGE_FILES,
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
        if not 9 <= self.frames <= 97 or (self.frames - 1) % 8:
            raise ValueError("Frames must be 8n + 1, between 9 and 97.")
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


def voice_command(text: str, reference: Path, reference_text: str, output_dir: Path, python: str) -> list[str]:
    return [
        python, "-m", "mlx_audio.tts.generate",
        "--model", VOICE_MODEL, "--text", text,
        "--ref_audio", str(reference), "--ref_text", reference_text,
        "--output_path", str(output_dir), "--file_prefix", "narration",
        "--join_audio",
    ]


def mux_command(video: Path, audio: Path, output: Path) -> list[str]:
    return [
        "ffmpeg", "-y", "-i", str(video), "-i", str(audio),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "copy", "-c:a", "aac", "-af", "apad",
        "-shortest", "-movflags", "+faststart", str(output),
    ]


def run_command(command: list[str], timeout: int = 3600) -> str:
    try:
        result = subprocess.run(
            command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, errors="replace", timeout=timeout, check=False,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(f"Missing executable: {command[0]}. See README setup instructions.") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"Generation timed out after {timeout} seconds.") from exc
    if result.returncode:
        raise RuntimeError(f"Command failed ({result.returncode}):\n{result.stdout[-3000:]}")
    return result.stdout[-3000:]
