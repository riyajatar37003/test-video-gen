from pathlib import Path
import sys
from threading import Event, Thread

import pytest

from studio.pipeline import (
    RenderRequest, lipdub_command, lipdub_download_command, lipdub_lora_download_command,
    model_download_command, model_files, mux_command, run_command, video_command, voice_command,
)


def test_video_command_uses_cfg_for_negative_prompt_and_reference_image(tmp_path):
    request = RenderRequest(
        prompt="A tracking shot of a fox",
        negative_prompt="watermark, blur",
        guidance=3.5,
        model="ltx-2.3-q4",
        frames=49,
        width=704,
        height=480,
        seed=42,
        image=tmp_path / "photo.png",
    )
    command = video_command(request, tmp_path / "video.mp4", tmp_path / "runtime")
    assert command[:7] == [
        "uv", "run", "--project", str(tmp_path / "runtime"),
        "--python", "cpython-3.12-macos-aarch64", "--no-sync",
    ]
    assert "--one-stage" in command
    assert command[command.index("--model") + 1] == str(tmp_path / "models" / "ltx-2.3-q4")
    assert command[command.index("--negative-prompt") + 1] == "watermark, blur"
    assert command[command.index("--cfg-scale") + 1] == "3.5"
    assert command[command.index("--image") + 1] == str(tmp_path / "photo.png")
    assert "--low-ram" in command


def test_unsupported_model_is_rejected(tmp_path):
    request = RenderRequest("test", "", 3, "other", 49, 704, 480, 42)
    with pytest.raises(ValueError, match="Unsupported model"):
        video_command(request, tmp_path / "out.mp4", tmp_path)


def test_download_only_fetches_one_stage_weights(tmp_path):
    files = model_files()
    assert "transformer-dev.safetensors" in files
    assert "connector.safetensors" in files
    assert "vae_decoder.safetensors" in files
    assert "transformer-distilled.safetensors" not in files
    assert not any("lora" in name for name in files)
    command = model_download_command("ltx-2.3-q4", tmp_path / "ltx-2-mlx")
    assert command[command.index("--repo") + 1] == "dgrauet/ltx-2.3-mlx-q4"
    assert command[command.index("--destination") + 1] == str(tmp_path / "models" / "ltx-2.3-q4")


def test_voice_command_uses_reference_and_text_without_shell(tmp_path):
    command = voice_command(
        "Say hello", tmp_path / "voice.wav", "Reference words",
        tmp_path / "output", "/venv/bin/python",
    )
    assert command[:3] == ["/venv/bin/python", "-m", "mlx_audio.tts.generate"]
    assert command[command.index("--ref_audio") + 1] == str(tmp_path / "voice.wav")
    assert command[command.index("--ref_text") + 1] == "Reference words"
    assert command[command.index("--text") + 1] == "Say hello"


def test_run_command_reports_output_while_process_is_still_running():
    first_line = Event()
    results = []

    def execute():
        results.append(run_command(
            [sys.executable, "-u", "-c",
             "import time; print('model loaded', flush=True); time.sleep(1); print('frame 1/25', flush=True)"],
            timeout=5,
            on_output=lambda line: first_line.set() if "model loaded" in line else None,
        ))

    worker = Thread(target=execute)
    worker.start()
    try:
        assert first_line.wait(3), "First line did not arrive before process completed"
        assert worker.is_alive()
    finally:
        worker.join(timeout=4)
    assert results and "frame 1/25" in results[0]


def test_run_command_times_out_even_when_engine_is_silent():
    with pytest.raises(RuntimeError, match="timed out"):
        run_command(
            [sys.executable, "-u", "-c", "import time; time.sleep(3)"],
            timeout=0.2,
            on_output=lambda line: None,
        )


def test_run_command_can_stream_video_without_a_deadline():
    lines = []
    run_command(
        [sys.executable, "-u", "-c", "print('render complete')"],
        timeout=None, on_output=lines.append,
    )
    assert lines == ["render complete"]


def test_lipdub_download_adds_only_required_weights_to_existing_snapshot(tmp_path):
    runtime = tmp_path / "ltx-2-mlx"
    snapshot = tmp_path / "snapshots" / ("f" * 40)
    snapshot.mkdir(parents=True)
    model = tmp_path / "models" / "ltx-2.3-q4"
    model.parent.mkdir()
    model.symlink_to(snapshot, target_is_directory=True)

    command = lipdub_download_command("ltx-2.3-q4", runtime)
    assert command[command.index("--revision") + 1] == "f" * 40
    assert command[command.index("--destination") + 1] == str(model)
    assert "transformer-distilled-1.1.safetensors" in command
    assert "spatial_upscaler_x2_v1_1.safetensors" in command
    assert "spatial_upscaler_x2_v1_1_config.json" in command
    assert "ltx-2.3-22b-distilled-lora-384.safetensors" not in command


def test_lipdub_uses_reference_video_and_gated_lora(tmp_path):
    runtime = tmp_path / "ltx-2-mlx"
    command = lipdub_command(
        "A person speaks", tmp_path / "dub-reference.mp4", tmp_path / "lipdub.mp4",
        runtime, "ltx-2.3-q4", 512, 320, 5,
    )
    assert command[command.index("--reference-video") + 1] == str(tmp_path / "dub-reference.mp4")
    assert command[command.index("--model") + 1] == str(tmp_path / "models" / "ltx-2.3-q4")
    assert command[command.index("--lora") + 1] == str(
        tmp_path / "models" / "lipdub-lora" / "ltx-2.3-22b-ic-lora-dubit-0.9.safetensors"
    )
    assert "--low-ram" in command
    assert lipdub_lora_download_command(runtime)[-1] == "ltx-2.3-22b-ic-lora-dubit-0.9.safetensors"


def test_mux_keeps_full_video_when_narration_is_short(tmp_path):
    command = mux_command(tmp_path / "video.mp4", tmp_path / "voice.wav", tmp_path / "final.mp4")
    assert command[command.index("-af") + 1] == "apad"
    assert "-shortest" in command


def test_render_request_rejects_invalid_dimensions_and_frames():
    with pytest.raises(ValueError, match="divisible by 32"):
        RenderRequest("test", "", 3, "ltx-2.3-q4", 49, 700, 480, 42).validate()
    with pytest.raises(ValueError, match="8n"):
        RenderRequest("test", "", 3, "ltx-2.3-q4", 48, 704, 480, 42).validate()


@pytest.mark.parametrize("model", ["ltx-2.3-q4", "ltx-2.3-q8"])
def test_large_local_shot_is_forwarded_to_engine_without_machine_specific_cap(tmp_path, model):
    request = RenderRequest("test", "", 3, model, 481, 1280, 768, 42)
    command = video_command(request, tmp_path / "out.mp4", tmp_path / "runtime")
    assert command[command.index("--frames") + 1] == "481"
    assert command[command.index("--width") + 1] == "1280"
    assert command[command.index("--height") + 1] == "768"


def test_render_request_accepts_small_aligned_resolution():
    RenderRequest("test", "", 3, "ltx-2.3-q4", 9, 128, 128, 42).validate()
