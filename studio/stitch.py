"""Normalize mixed clips and join them without losing audio at cuts."""

import json
import math
import subprocess
from pathlib import Path


def clip_info(path: Path) -> dict:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=codec_type,width,height", "-of", "json", str(path)],
        capture_output=True, text=True, timeout=20, check=False,
    )
    if result.returncode:
        raise ValueError(f"Cannot read video {path.name}: {result.stderr[-300:]}")
    info = json.loads(result.stdout)
    video = next((stream for stream in info.get("streams", []) if stream["codec_type"] == "video"), None)
    duration = float(info.get("format", {}).get("duration", 0))
    if not video or not math.isfinite(duration) or duration <= 0:
        raise ValueError(f"{path.name} needs a video stream and a positive duration.")
    return {
        "duration": duration, "width": video["width"], "height": video["height"],
        "audio": any(stream["codec_type"] == "audio" for stream in info["streams"]),
    }


def stitch_command(paths: list[Path], infos: list[dict], output: Path) -> list[str]:
    width, height = infos[0]["width"], infos[0]["height"]
    if width <= 0 or height <= 0 or width % 2 or height % 2:
        raise ValueError("The first clip needs positive, even dimensions for H.264.")
    command = ["ffmpeg", "-hide_banner", "-nostdin", "-y"]
    for path in paths:
        command.extend(["-i", str(path)])
    filters = []
    for index, info in enumerate(infos):
        duration = f"{info['duration']:.6f}"
        filters.append(
            f"[{index}:v:0]fps=24,scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,setpts=PTS-STARTPTS[v{index}]"
        )
        if info["audio"]:
            filters.append(
                f"[{index}:a:0]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                f"apad,atrim=duration={duration},asetpts=PTS-STARTPTS[a{index}]"
            )
        else:
            filters.append(
                f"anullsrc=channel_layout=stereo:sample_rate=48000,"
                f"atrim=duration={duration},asetpts=PTS-STARTPTS[a{index}]"
            )
    inputs = "".join(f"[v{index}][a{index}]" for index in range(len(paths)))
    filters.append(f"{inputs}concat=n={len(paths)}:v=1:a=1[v][a]")
    return [
        *command, "-filter_complex", ";".join(filters),
        "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "medium",
        "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart", str(output),
    ]
