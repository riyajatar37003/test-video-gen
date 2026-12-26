# Frameforge Local

**A100 experiment branch:** See [docs/A100.md](docs/A100.md) for a separate, optional Element AI GPU setup. It offloads video only; the Apple Silicon q4/q8 workflow below stays unchanged, and voice/LipDub do not move to the GPU. Do not select the A100 model unless its job and local tunnel are running.

**Longer videos:** Both Mac q4/q8 and A100 modes now accept custom 8n + 1 frame counts and dimensions without a machine-specific preset cap. This does **not** guarantee that a particular Mac or GPU can render them; memory and job lifetime still apply. The already-running A100 worker retains its older limit until a new worker is started. Open the [Cut Room](http://127.0.0.1:8001/stitch) to arrange finished shots or upload MP4/MOV clips into one longer film, without starting a GPU job. See the [longer-video guide](docs/STITCHING.md) for continuity, audio, and file-size guidance.

### Use the Cut Room

1. If the A100-branch UI is not running, start it in a terminal:

   ```bash
   cd ~/Projects/frameforge-a100
   uv run --python cpython-3.12-macos-aarch64 --no-sync \
     uvicorn studio.app:app --host 0.0.0.0 --port 8001
   ```

   Open http://127.0.0.1:8001/stitch on this Mac, or
   `http://<mac-ip>:8001/stitch` from another device on the network.
   **Stitching does not need an A100 tunnel or a model download.**
   This server has no authentication: anyone who can reach it can submit
   jobs and access videos. Use a trusted network; do not expose it to the
   public internet. To generate new A100 shots, use the worker and tunnel
   setup in [docs/A100.md](docs/A100.md).
2. Under **Finished Frameforge shot**, choose a completed video. The selector
   identifies cuts/shots by type, duration, and the first eight job-ID
   characters; selecting a shot previews it and shows its full file path.
   Click **Add shot**. Repeat for a second shot. Alternatively, choose MP4/MOV
   files under **Add video clips**; you may mix files and finished shots.
   If an older completed shot is missing from the selector, choose its
   `.data/<job-id>/video.mp4` (or `final.mp4`) as a file instead.
3. In **02 / The Sequence**, use the up/down buttons to set the order. Click
   **Stitch my film** and watch the edit status on the right.
4. Play or **Download your film** when it finishes. The exact saved path is
   shown beside the result. A100 branch files live in
   `/Users/riyaj.atar/Projects/frameforge-a100/.data/<job-id>/video.mp4`
   (generated videos with narration use `final.mp4`); uploaded source files
   for a cut remain under `.data/<stitch-id>/sources/`.

The Mac-only UI at `:8000` has its *own* `.data` folder and shot selector.
To mix videos across the two apps, download an MP4 from one and choose it
under **Add video clips** in the other. The [API map](docs/API.md) names every
route and explains the render/stitch flows; the live interactive API list is
at http://127.0.0.1:8001/docs (JSON schema: `/openapi.json`).

An on-device video + narrated-voice studio for Apple Silicon Macs. Text-to-video and reference-image-to-video normally use the MLX LTX-2.3 engine. Narration uses MLX Audio CSM-1B's preset voice unless you provide a clip to clone a specific speaker; an experimental LipDub option can then animate a speaking character to either voice on local models. The UI exposes a negative prompt, classifier-free guidance (CFG), seed, reference image, and narration. The default q4/q8 workflow stays on your Mac; selecting A100 sends the prompt and optional reference image to Element AI, then copies the MP4 back.

## Set up on a 24 GB Apple Silicon Mac

This runs on an **M-series Mac, not an Intel Mac**. You need internet for the first download, `git`, `uv`, `ffmpeg`, and free **disk** space (separate from 24 GB unified memory). Budget at least **35 GB free for video**, **42 GB for video + cloned voice**, or **60 GB for video + voice + experimental lip sync**, including cache and output headroom. Check with `df -h .` before starting. Model licenses may restrict use; review the linked model cards.

### 1. Install the app and video runtime

From a fresh terminal, install [Homebrew](https://brew.sh/) if needed. If `git` is missing, install Apple's command-line tools with `xcode-select --install`. Then:

```bash
git clone https://github.com/riyajatar37003/test-video-gen.git frameforge-local
cd frameforge-local
brew install uv ffmpeg
uv sync --python cpython-3.12-macos-aarch64 --extra voice
bash scripts/install-video.sh
```

If you already have this repo locally, **skip `git clone`** and run the remaining commands from its root. The `--extra voice` install adds MLX Audio/CSM support; it does not download model weights. `install-video.sh` installs the MLX video engine, also without weights. `uv` selects arm64 Python 3.12; do not use an x86_64/Rosetta Python.

### 2. Download the q4 video model and Gemma encoder

```bash
bash scripts/download-model.sh ltx-2.3-q4
```

This downloads only the required one-stage files from `dgrauet/ltx-2.3-mlx-q4` (**~19.5 GB**) and the shared `mlx-community/gemma-3-12b-it-4bit` text encoder (**~8 GB**). It shows per-file progress in the terminal. Both are **required** for text-to-video and image-to-video; the video weights are saved to Hugging Face's cache and linked at `.runtime/models/ltx-2.3-q4`, while Gemma stays in its cache. The same weights are reused for future renders.

### 3. Download the voice-cloning model

```bash
bash scripts/download-model.sh ltx-2.3-q4 --voice
```

This reuses the video and Gemma files from step 2 and downloads `mlx-community/csm-1b` (**~6.2 GB**) for narration. **A voice sample is not required.** Type the words to speak and CSM uses the public model's included conversational voice prompt. To clone a specific speaker instead, upload a clean **5–15 second** voice sample, provide its exact transcript, and confirm you own the voice or have the speaker's permission. Without lip sync, either voice is added as a **voiceover**; it does not animate the character's mouth.

### 4. Download the LipDub models for lip sync

Lip sync is a separate, **experimental** pass. First [accept the Dub-It LoRA license](https://huggingface.co/Lightricks/LTX-2.3-22b-IC-LoRA-DubIt) in your Hugging Face account, then authenticate and download:

```bash
uv run --python cpython-3.12-macos-aarch64 --extra voice hf auth login
bash scripts/download-model.sh ltx-2.3-q4 --lip-sync
```

The `--lip-sync` command reuses steps 2–3 and adds the gated `Lightricks/LTX-2.3-22b-IC-LoRA-DubIt` LoRA (**~2.5 GB**), a distilled video transformer (**~11.3 GB**), and a spatial upscaler (**~1 GB**). If you skipped step 3, it downloads CSM-1B too. Accepting the license shares your Hugging Face account details with the model publisher; the app cannot do this for you. You need **~21 GB additional free disk after steps 2–3** for weights, intermediate files, and headroom. On this Mac there were only ~19 GiB free after the q4 render, so the LipDub weights were **not downloaded or tested end to end**. The UI checkbox needs a short script and a visible speaking face, but **no voice sample** if you use the default voice. A license error stops the job rather than silently delivering an unsynced voiceover.

### 5. Check saved models, then start the UI

```bash
ls -l .runtime/models/
du -sh ~/.cache/huggingface/hub/models--dgrauet--ltx-2.3-mlx-q4
du -sh ~/.cache/huggingface/hub/models--mlx-community--gemma-3-12b-it-4bit
du -sh ~/.cache/huggingface/hub/models--mlx-community--csm-1b
bash scripts/run.sh
```

The CSM directory exists only after step 3 or 4; for lip sync, `.runtime/models/lipdub-lora` appears after step 4. Open http://127.0.0.1:8000/ and click **Try a sample shot**, then **Generate my scene**. The sample uses q4, 512x320, and 25 frames with no narration; to test the default voice, type a short script before generating. If you skipped any model download, the first relevant render downloads missing weights and displays approximate cache sizes. Output files live under `.data/<job-id>/`; `final.mp4` has narration (default or cloned), and `video.mp4` is the original render. Do not expose the local server to a network: it has no authentication.

**q8 alternative:** Use `bash scripts/download-model.sh ltx-2.3-q8` instead of step 2 (and `ltx-2.3-q8 --voice` / `ltx-2.3-q8 --lip-sync` in later steps). Its selected video weights are ~28.8 GB plus the same shared Gemma, and lip sync requires still more q8 weights; q4 is the safer choice for 24 GB. For an external SSD, offline use, retries, and exact cache paths, see [Downloading and storing models](docs/MODELS.md).

## Supported models

| Role | Model / Hugging Face ID | Input | Approx. download | 24 GB guidance |
| --- | --- | --- | --- | --- |
| Default video | [LTX-2.3 MLX q4](https://huggingface.co/dgrauet/ltx-2.3-mlx-q4) `dgrauet/ltx-2.3-mlx-q4` | Text or image + prompt | ~19.5 GB selected weights | Recommended; supports negative prompt + CFG in one-stage mode |
| Alternative video | [LTX-2.3 MLX q8](https://huggingface.co/dgrauet/ltx-2.3-mlx-q8) `dgrauet/ltx-2.3-mlx-q8` | Text or image + prompt | ~28.8 GB selected weights | Possible with `--low-ram`, but q4 is safer and 32 GB+ is preferable |
| Experimental A100 video | [LTX-2.3 Diffusers](https://huggingface.co/diffusers/LTX-2.3-Diffusers) `diffusers/LTX-2.3-Diffusers` | Text or image + prompt | ~101 GB listed weight files on Element AI volume; allow 130 GB free | Requires A100 80 GB and tunnel; separate CUDA weights; no A100 LipDub |
| Required text encoder | [Gemma 3 12B 4-bit](https://huggingface.co/mlx-community/gemma-3-12b-it-4bit) `mlx-community/gemma-3-12b-it-4bit` | Text prompt encoding for either video model | ~8 GB; shared | Downloaded with q4 or q8 |
| Narration and voice cloning | [CSM-1B](https://huggingface.co/mlx-community/csm-1b) `mlx-community/csm-1b` | Script alone for default voice; sample + transcript for cloning | ~6.2 GB | Needed for narration, not plain video |
| Lip sync | [Dub-It IC-LoRA](https://huggingface.co/Lightricks/LTX-2.3-22b-IC-LoRA-DubIt) `Lightricks/LTX-2.3-22b-IC-LoRA-DubIt` | Local generated video + default or cloned narration | ~2.5 GB LoRA + ~12.3 GB extra q4 video weights | Gated license; experimental local two-stage pass only |

These are the components **used by this app**, not every model the underlying runtimes can load. Choose q4 or q8 for local video; the A100 option follows [separate setup](docs/A100.md). Gemma is required for local q4/q8, CSM is needed for local narration, and Dub-It is only available for local lip sync. The local app downloads selected one-stage files, not the complete q4 (~60 GB) or q8 (~88 GB) repositories. Other interesting but **not wired into this app** options include [Wan2.1 T2V 1.3B in MLX](https://github.com/ml-explore/mlx-examples/tree/main/video/wan2.1) and LTX-2.5 q4. LTX's distilled generation is faster but lacks normal CFG; both the local one-stage and remote full model honor negative prompts and guidance. CFG guidance default is 3.0.

## Workflow

1. Describe **one shot**: subject, action, camera movement, setting, lighting. Select an optional still image to anchor the opening frame.
   For a first text-to-video test, click **Try a sample shot** in the UI; it fills a fox prompt and smaller 512x320 / 25-frame settings. Then click **Generate my scene**. The button never starts a render on its own.
2. Put unwanted artifacts in *Things to avoid*; start at guidance 3 and only raise it if the prompt is being ignored. Change the seed to explore alternatives.
3. Start with 25–49 frames; enter any shot length on the 8n + 1 frame grid (25 frames = 1 second, 241 = 10 seconds at 24 FPS). Width and height must be multiples of 32 and at least 64 pixels. The 704×480 default is a starting point, not a hardware limit; longer or larger renders need more memory and can fail on your Mac or GPU.
4. For narration, enter a short script. Leave the voice upload empty for CSM's default voice. To clone a speaker instead, add a clean sample, its exact transcript, and permission. Enable **Lip-sync** only for a shot with a visible speaking face; otherwise leave it off for the faster voiceover.
5. After submitting, look under the viewfinder for **RUNNING / current stage**, the **Job ID**, and the **ENGINE / LIVE LOG**. Click **Copy link** to save the `?job=<id>` URL; it reconnects after a browser refresh and updates every two seconds. Engine output is shown live for jobs started after this logging update; the full log stays in `.data/<job-id>/render.log`. Older jobs started before the update cannot retroactively show logs. Model cache bars show weight downloads, **not video-generation progress**; inference has no percent or ETA. Download the MP4 and optional WAV when complete. Jobs and uploads live in `.data/` and are not automatically deleted. Do not restart the service mid-render: that interrupts active work. Completed jobs save their status to `.data/<job-id>/job.json` and remain available after a restart.

See [Video director guide](docs/VIDEO-GUIDE.md) or invoke the included [video-director skill](.claude/skills/video-director/SKILL.md) in a compatible assistant. The UI is intentionally limited to one render at a time to avoid unified-memory contention.

Video renders have no app-imposed deadline; set `FRAMEFORGE_RENDER_TIMEOUT_SECONDS` to a positive value before starting the Mac UI if you want one. Toolkit A100 jobs have their own lifetime, controlled by `EAI_MAX_HOURS` when starting a worker.

### Download interruptions

On unreliable connections, a partially downloaded model can be resumed by clicking **Generate my scene** again or rerunning `bash scripts/download-model.sh ltx-2.3-q4`. The app uses longer download timeouts and two concurrent file downloads.

## Development

```bash
uv run --python cpython-3.12-macos-aarch64 --extra test python -m pytest -q
```

Tests check request validation, command construction, and API input handling. First-time downloads require internet and free disk; q4/q8 inference runs locally with the downloaded weights and an Apple GPU. Automated tests do not exercise model downloads or inference. Short q4 and A100 text-to-video samples were rendered; A100 image-to-video, narration (default or cloned), and LipDub have not been verified end to end. The optional A100 backend needs a running GPU job and local tunnel, and neither backend has server authentication. Do not generate cloned speech for someone without their consent.
