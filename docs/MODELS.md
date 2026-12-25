# Downloading and storing models

Run these commands from the `frameforge-local` repository root. Model weights are **not** stored in GitHub or inside the tracked repository. The video runtime's source code lives in `.runtime/ltx-2-mlx/`; it is installed by `bash scripts/install-video.sh`, but that command does **not** download model weights.

## What gets downloaded

| Use | Hugging Face repository | Data fetched by this app | When |
| --- | --- | --- | --- |
| Recommended video (q4) | [`dgrauet/ltx-2.3-mlx-q4`](https://huggingface.co/dgrauet/ltx-2.3-mlx-q4) | About 19.5 GB decimal (18 GiB) of one-stage files | First q4 render or pre-download |
| Higher-bit video (q8) | [`dgrauet/ltx-2.3-mlx-q8`](https://huggingface.co/dgrauet/ltx-2.3-mlx-q8) | About 28.8 GB decimal of one-stage files | First q8 render or pre-download |
| Experimental A100 CUDA video | [`diffusers/LTX-2.3-Diffusers`](https://huggingface.co/diffusers/LTX-2.3-Diffusers) | About 101 GB of listed weight files; allow 130 GB free on Element AI data volume | First A100 render only, cached remotely; see [A100 setup](A100.md) |
| Shared text encoder | [`mlx-community/gemma-3-12b-it-4bit`](https://huggingface.co/mlx-community/gemma-3-12b-it-4bit) | About 8 GB decimal (7.5 GiB) | First video inference or pre-download; shared by q4 and q8 |
| Optional narration / voice cloning | [`mlx-community/csm-1b`](https://huggingface.co/mlx-community/csm-1b) | About 6.2 GB decimal | First narration with a script, default voice or cloned; requires the `voice` extra |
| Optional LipDub LoRA | [`Lightricks/LTX-2.3-22b-IC-LoRA-DubIt`](https://huggingface.co/Lightricks/LTX-2.3-22b-IC-LoRA-DubIt) | About 2.47 GB decimal, plus ~11.32 GB distilled transformer and ~1 GB spatial upscaler for q4 (more for q8) | First lip sync or `--lip-sync` pre-download; gated license |

Download size is **disk space**, not unified-memory usage. Allow at least **35 GB free** for a fresh q4 setup and outputs, more if you want q8, voice, or multiple models. This app fetches the dev transformer, connector, VAEs, vocoder, and configuration files needed by its one-stage CFG mode. It does not fetch the entire q4 (~60 GB) or q8 (~88 GB) weight repositories. Estimates may change if model maintainers update files. Review each model card's license and terms before use.

## Download before rendering

```bash
bash scripts/install-video.sh                  # one-time runtime install
bash scripts/download-model.sh ltx-2.3-q4      # q4 video + shared Gemma weights
bash scripts/download-model.sh ltx-2.3-q4 --voice     # add CSM-1B default/clone narration weights
# After accepting the gated Dub-It license and running `hf auth login`:
# bash scripts/download-model.sh ltx-2.3-q4 --lip-sync  # add LoRA and extra video weights
# bash scripts/download-model.sh ltx-2.3-q8    # optional; needs more disk/RAM
bash scripts/run.sh
```

The script displays Hugging Face file progress in the terminal. It uses the *same cache* as the UI; a later render does not need a second copy. You can also skip the pre-download command: submitting a render downloads q4 or q8 automatically and the UI displays approximate cached sizes. A video pre-download links the selected files to `.runtime/models/<model-id>`; Gemma uses its Hugging Face cache directly. `--voice` pre-downloads the CSM voice model without requiring LipDub; without pre-download, MLX Audio obtains it automatically on first use. `--lip-sync` also ensures CSM is cached.

## Optional lip sync

Narration and lip sync are **separate steps**. A script alone uses CSM's preset conversational voice (the public model's included prompt); a reference clip, exact transcript, and consent clone a specific speaker. By default, narration is added to the video without changing its mouth movements. If you check **Lip-sync**, Frameforge adds either voice to the generated clip, then runs the experimental LTX-2.3 LipDub IC-LoRA pipeline on it. It remuxes the original narration WAV onto the final MP4 to avoid the LipDub vocoder's audio artifacts. This works best with a clear, visible face that appears to be speaking; it cannot reliably animate a character that is off-screen, and it is not guaranteed to match every word.

This option requires **approximately 21 GB more** than a downloaded q4 video + Gemma: ~11.3 GB distilled transformer, ~1 GB upscaler, ~2.5 GB LipDub LoRA, and ~6.2 GB CSM voice model. Leave additional headroom for intermediate videos and cache. It also requires the `voice` extra; permission to clone the speaker is only needed if you upload their recording. The LoRA is gated: you must [accept Lightricks' terms](https://huggingface.co/Lightricks/LTX-2.3-22b-IC-LoRA-DubIt) yourself; accepting the gate shares your Hugging Face account details with the publisher. The app does not accept terms for you.

```bash
uv sync --python cpython-3.12-macos-aarch64 --extra voice
uv run --python cpython-3.12-macos-aarch64 --extra voice hf auth login
bash scripts/download-model.sh ltx-2.3-q4 --lip-sync
bash scripts/run.sh
```

Use the same `HF_HOME` in every command if you cache on an external SSD. The first opt-in render also downloads missing LipDub files automatically, but a license/authentication error stops the job; it does not silently fall back to an unsynced voiceover. The initial video uses one-stage CFG and negative prompts. LipDub itself is a second, two-stage, `--low-ram` video pass and does not expose those CFG controls. On a 24 GB Mac, **LipDub is not yet validated end to end in this app**; test short shots and expect extra time, disk use, and possible face drift. The current Mac had only ~19 GiB free after its q4 render, so no gated weights were downloaded for verification.

## Where files are saved

With default settings (`~` means your home directory):

```text
~/.cache/huggingface/hub/models--dgrauet--ltx-2.3-mlx-q4/           q4 files and partial downloads
~/.cache/huggingface/hub/models--dgrauet--ltx-2.3-mlx-q8/           q8, only if selected
~/.cache/huggingface/hub/models--mlx-community--gemma-3-12b-it-4bit/ shared text encoder
~/.cache/huggingface/hub/models--mlx-community--csm-1b/            voice, only if requested
~/.cache/huggingface/hub/models--Lightricks--LTX-2.3-22b-IC-LoRA-DubIt/ optional lip sync LoRA
.runtime/models/ltx-2.3-q4                                         symlink into the q4 snapshot, not another copy
.runtime/models/ltx-2.3-q8                                         analogous q8 symlink, if downloaded
.runtime/models/lipdub-lora                                         symlink into the gated LoRA snapshot, if downloaded
.data/<job-id>/video.mp4                                            generated video
.data/<job-id>/dub-reference.mp4                                    video + narration sent to LipDub, if selected
.data/<job-id>/lipdub.mp4                                           experimental lip-synced video, if selected
.data/<job-id>/final.mp4                                            video with default or cloned narration (lip-synced if selected)
.data/<job-id>/narration.wav                                        generated narration, when requested
```

The project `.gitignore` excludes `.runtime/` and `.data/`. The weights, samples, and outputs stay on your machine, not in the pushed Git repo. A successful real sample render on this machine produced `.data/c69b31eb86094cf0ab8b497b9f53d95a/video.mp4` (1.04 seconds); that job-specific path is an example, not a permanent fixture.

To inspect the files actually present:

```bash
du -sh ~/.cache/huggingface/hub/models--dgrauet--ltx-2.3-mlx-q4
du -sh ~/.cache/huggingface/hub/models--mlx-community--gemma-3-12b-it-4bit
ls -l .runtime/models/
ls -lh .data/<your-job-id>/
```

Use a real job ID in the last command (omit the angle brackets). The UI's cached-byte number includes **all** blobs already in that repository's cache, including incomplete and previously attempted files; it is approximate progress, not verified downloaded bytes for the selected files. The count can briefly exceed the estimated one-stage size if extra files were cached by an earlier attempt. Model readiness is signaled by a valid `.runtime/models/<model-id>` symlink; a working render still needs the text encoder and inference to finish.

## Use an external SSD

Set the cache location *before* downloading. Keep the same setting in every terminal used to pre-download or run the app:

```bash
mkdir -p "/Volumes/My SSD/frameforge-hf"
export HF_HOME="/Volumes/My SSD/frameforge-hf"
bash scripts/download-model.sh ltx-2.3-q4
bash scripts/run.sh
```

Replace `/Volumes/My SSD` with your mounted disk path. `HF_HOME` makes the weight cache live under `$HF_HOME/hub/`; `HF_HUB_CACHE` can override that hub directory if you already use a custom Hugging Face cache. The app's progress endpoint honors both. Keep the SSD mounted while generating. Changing these variables **after** a download does not move existing files: the runtime will use the new empty cache, and `.runtime/models/<model-id>` may still link to the old snapshot. Do not move or delete caches or symlinks while a render is active.

## Interruptions, offline use, and troubleshooting

- If a connection closes partway through a large file, `studio/download_model.py` retries transient transport errors using Hugging Face's partial-file cache. To resume after a stopped job, rerun `bash scripts/download-model.sh ltx-2.3-q4` or submit a *new* render. An old failed job does not restart itself.
- Downloads use Hugging Face's default transfer method and verified HTTPS. The scripts allow longer download timeouts. If Xet transfer fails on your connection, you can try `HF_HUB_DISABLE_XET=1 bash scripts/download-model.sh ltx-2.3-q4` to use standard HTTP without disabling TLS verification.
- Once the selected video files, the Gemma encoder, and (if needed) the voice and LipDub weights are fully cached, you can set `HF_HUB_OFFLINE=1` before `bash scripts/run.sh`. A missing file will then fail instead of downloading. Network is needed for the initial download, not for local inference.
- Jobs are serialized to conserve Mac unified memory. Open `http://127.0.0.1:8000/?job=<job-id>` for live logs and approximate video/text cache sizes. Do not restart the server during a render; completed jobs are restored from their saved `.data/<job-id>/job.json` status after a restart.
- Check available disk with `df -h .` and check generated media with `ffprobe -v error -show_entries format=duration,size -of default=noprint_wrappers=1 .data/<job-id>/video.mp4`.
- Deleting a cache, model symlink, or `.data/` output can remove data you may need. Inspect paths first; this guide deliberately does not automate deletion.
