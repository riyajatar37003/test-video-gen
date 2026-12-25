# Frameforge Local

An on-device video + narrated-voice studio for Apple Silicon Macs. Text-to-video and reference-image-to-video use the MLX LTX-2.3 engine. The optional short-clip voice cloning path uses MLX Audio CSM-1B; an experimental LipDub option can then animate a speaking character to that voice. The UI exposes a negative prompt, classifier-free guidance (CFG), seed, reference image, and narration. Files stay on your Mac; model weights are downloaded from Hugging Face on first use.

## Get started (24 GB Apple Silicon)

Requires macOS on M-series hardware, `git`, `uv`, `ffmpeg`, Python 3.12, internet for initial weights, and at least **35 GB of free disk** for the default one-stage video weights (~20 GB) plus their separate Gemma text encoder (~8 GB), cache, and outputs (more for the optional voice model). Models may have separate license/use conditions; review their model cards before commercial use.

```bash
brew install ffmpeg uv             # if not already installed
uv sync --python cpython-3.12-macos-aarch64   # arm64, not Rosetta/x86_64
bash scripts/install-video.sh     # clones & installs upstream MLX video engine
bash scripts/run.sh
```

Open http://127.0.0.1:8000 . The first render fetches only the weights needed by the one-stage pipeline; allow ample free disk space and time. Do not expose this local server to a network: it has no user authentication. With 24 GB unified memory, start at 704x480, 25 or 49 frames, q4, and close other memory-heavy applications. Renders may take several minutes or longer depending on chip and settings.

To download and save weights **before** submitting a render, run `bash scripts/download-model.sh ltx-2.3-q4`. It shows file progress in the terminal and caches both the selected q4 files and the shared Gemma text encoder. See [Downloading and storing models](docs/MODELS.md) for exact cache and output locations, estimated sizes, resume/offline steps, and external-SSD setup. Lip sync needs substantially more storage and a separate gated model license; it is not part of the default download.

To enable narrated voice cloning (optional):

```bash
uv sync --python cpython-3.12-macos-aarch64 --extra voice
bash scripts/run.sh
```

Upload a clean **5–15 second** voice sample and provide its exact transcript, plus the text to speak. Obtain the speaker's permission first. By default, the app replaces model audio with the narrated track and pads short narration with silence to keep the full video: this is a **voiceover, not lip sync**. For a character with a visible speaking face, the optional **Lip-sync** checkbox runs a separate experimental two-stage LipDub pass using that cloned speech. The extra q4 weights (~12.3 GB), gated [Dub-It LoRA](https://huggingface.co/Lightricks/LTX-2.3-22b-IC-LoRA-DubIt) (~2.5 GB), and voice model (~6.2 GB) require about **21 GB of additional disk** beyond the default q4/Gemma setup. Accept the LoRA's license yourself on Hugging Face, run `uv run --python cpython-3.12-macos-aarch64 --extra voice hf auth login`, then use `bash scripts/download-model.sh ltx-2.3-q4 --lip-sync` to prefetch. Allow more than 21 GB for outputs and download overhead. LipDub on this 24 GB Mac has **not been verified end to end**; see [the model guide](docs/MODELS.md#optional-lip-sync) for limitations.

## Supported models

| Role | Model / Hugging Face ID | Input | Approx. download | 24 GB guidance |
| --- | --- | --- | --- | --- |
| Default video | [LTX-2.3 MLX q4](https://huggingface.co/dgrauet/ltx-2.3-mlx-q4) `dgrauet/ltx-2.3-mlx-q4` | Text or image + prompt | ~20 GB selected weights + ~8 GB shared Gemma encoder | Recommended; supports negative prompt + CFG in one-stage mode |
| Optional video | [LTX-2.3 MLX q8](https://huggingface.co/dgrauet/ltx-2.3-mlx-q8) `dgrauet/ltx-2.3-mlx-q8` | Text or image + prompt | ~29 GB selected weights + ~8 GB shared Gemma encoder | Possible with `--low-ram`, but q4 is safer and 32 GB+ is preferable |
| Optional voice | [CSM-1B](https://huggingface.co/mlx-community/csm-1b) `mlx-community/csm-1b` | Short voice reference + transcript + script | ~6.2 GB | Run after video; no simultaneous models |
| Optional lip sync | [Dub-It IC-LoRA](https://huggingface.co/Lightricks/LTX-2.3-22b-IC-LoRA-DubIt) `Lightricks/LTX-2.3-22b-IC-LoRA-DubIt` | Generated video + cloned narration | ~2.5 GB LoRA + ~12.3 GB extra video weights | Gated license; experimental two-stage pass after voice cloning |

These are the models **selectable in this UI**, not an exhaustive list of models the underlying runtimes can load. This app downloads selected one-stage files, not the complete q4 (~60 GB) or q8 (~88 GB) repositories. Other interesting but **not wired into this app** options include [Wan2.1 T2V 1.3B in MLX](https://github.com/ml-explore/mlx-examples/tree/main/video/wan2.1) (text only at a practical 24 GB size) and LTX-2.5 q4 (larger download). LTX's distilled generation is faster but lacks normal CFG; this app deliberately uses `--one-stage` so the negative prompt and guidance controls actually work. CFG guidance default is 3.0. The q4 pack prioritizes fitting in memory over maximum quality.

## Workflow

1. Describe **one shot**: subject, action, camera movement, setting, lighting. Select an optional still image to anchor the opening frame.
   For a first text-to-video test, click **Try a sample shot** in the UI; it fills a fox prompt and smaller 512x320 / 25-frame settings. Then click **Generate my scene**. The button never starts a render on its own.
2. Put unwanted artifacts in *Things to avoid*; start at guidance 3 and only raise it if the prompt is being ignored. Change the seed to explore alternatives.
3. Start with 25–49 frames; only increase length after checking composition. Video dimensions must be multiples of 32 and at most 704×480 pixels in this 24 GB preset.
4. For narration, provide a clear reference sample, exact words spoken in that sample, your new script, and permission. Keep scripts short for short clips. Enable **Lip-sync** only for a shot with a visible speaking face; otherwise leave it off for the faster voiceover.
5. Watch job status in the viewfinder. Download the MP4 and optional WAV when complete. Jobs and uploads live in `.data/` and are not automatically deleted. Job status is in memory; after restarting the server, existing files remain on disk but old jobs cannot be reopened through the UI.

See [Video director guide](docs/VIDEO-GUIDE.md) or invoke the included [video-director skill](.claude/skills/video-director/SKILL.md) in a compatible assistant. The UI is intentionally limited to one render at a time to avoid unified-memory contention.

### Corporate TLS certificates

If the first render fails with `CERTIFICATE_VERIFY_FAILED` on a managed Mac, Python's bundled CA list may not contain the company's trusted inspection certificate even though Safari and `curl` work. Do **not** disable TLS verification. Export your company's trusted root from the macOS System keychain into a local bundle (replace `Zscaler` with the actual certificate name):

```bash
cat "$(uv run --project .runtime/ltx-2-mlx --python cpython-3.12-macos-aarch64 --no-sync python -m certifi)" > .runtime/ca-bundle.pem
security find-certificate -a -c 'Zscaler' -p /Library/Keychains/System.keychain >> .runtime/ca-bundle.pem
bash scripts/run.sh  # automatically uses the bundle if present
```

The exported bundle is ignored by Git. Only add a certificate your organization trusts.
On unreliable connections, a partially downloaded model can be resumed by clicking **Generate my scene** again; the app uses longer download timeouts and two concurrent file downloads.

## Development

```bash
uv run --python cpython-3.12-macos-aarch64 --extra test python -m pytest -q
```

Tests check request validation, command construction, and API input handling. Inference and first-time weight downloads require network, ample disk, and an Apple GPU; they are **not** covered by automated tests. The app has no cloud fallback and no server authentication. Do not generate cloned speech for someone without their consent.
