from pathlib import Path

import pytest

from studio.pipeline import RenderRequest, model_download_command, model_files, video_command, voice_command, mux_command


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


def test_mux_keeps_full_video_when_narration_is_short(tmp_path):
    command = mux_command(tmp_path / "video.mp4", tmp_path / "voice.wav", tmp_path / "final.mp4")
    assert command[command.index("-af") + 1] == "apad"
    assert "-shortest" in command


def test_render_request_rejects_invalid_dimensions_and_frames():
    with pytest.raises(ValueError, match="divisible by 32"):
        RenderRequest("test", "", 3, "ltx-2.3-q4", 49, 700, 480, 42).validate()
    with pytest.raises(ValueError, match="8n"):
        RenderRequest("test", "", 3, "ltx-2.3-q4", 48, 704, 480, 42).validate()
