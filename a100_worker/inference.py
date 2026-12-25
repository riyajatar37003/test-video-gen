"""LTX-2.3 Diffusers text/image-to-video on a CUDA A100."""

import gc
import os
from pathlib import Path
from typing import Callable

MODEL = "diffusers/LTX-2.3-Diffusers"
STEPS = 30
_pipe = None
_mode = None


def render(settings: dict, image: Path | None, output: Path, report: Callable[[str], None]) -> None:
    global _pipe, _mode
    if "OUT" in os.environ:
        os.environ.setdefault("HF_HOME", str(Path(os.environ["OUT"]).resolve().parents[2] / ".hf_cache"))

    import torch
    from diffusers import LTX2ImageToVideoPipeline, LTX2Pipeline
    from diffusers.utils import encode_video, load_image

    if not torch.cuda.is_available():
        raise RuntimeError("A CUDA GPU is required; the A100 worker cannot run on the Mac.")
    mode = "image" if image else "text"
    if _mode != mode:
        _pipe = None
        gc.collect()
        torch.cuda.empty_cache()
        report(f"Loading {MODEL} ({mode} mode); first run downloads CUDA weights to HF_HOME")
        cls = LTX2ImageToVideoPipeline if image else LTX2Pipeline
        pipe = cls.from_pretrained(MODEL, dtype=torch.bfloat16)
        pipe.enable_sequential_cpu_offload(device="cuda")
        pipe.vae.enable_tiling()
        _pipe, _mode = pipe, mode
    report("CUDA model ready; starting guided sampling")

    def progress(pipe, step: int, timestep, values: dict) -> dict:
        report(f"Sampling step {step + 1}/{STEPS}")
        return values

    arguments = {
        "prompt": settings["prompt"], "negative_prompt": settings["negative_prompt"],
        "width": settings["width"], "height": settings["height"],
        "num_frames": settings["frames"], "frame_rate": 24,
        "num_inference_steps": STEPS, "guidance_scale": settings["guidance"],
        "stg_scale": 1.0, "modality_scale": 3.0, "guidance_rescale": 0.7,
        "audio_guidance_scale": 7.0, "audio_stg_scale": 1.0,
        "audio_modality_scale": 3.0, "audio_guidance_rescale": 0.7,
        "spatio_temporal_guidance_blocks": [28], "use_cross_timestep": True,
        "generator": torch.Generator(device="cuda").manual_seed(settings["seed"]),
        "callback_on_step_end": progress, "output_type": "np", "return_dict": False,
    }
    if image:
        arguments["image"] = load_image(str(image))
    video, audio = _pipe(**arguments)
    report("Encoding MP4 with generated audio")
    encode_video(video[0], fps=24, audio=audio[0].float().cpu(),
                 audio_sample_rate=_pipe.vocoder.config.output_sampling_rate,
                 output_path=str(output))
