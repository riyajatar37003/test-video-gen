# A practical director's guide

## Write for a single shot

Use: **subject + action + environment + camera + light + mood**.

Example: "A lone cyclist rides past wet neon storefronts at night. The camera tracks beside them at walking speed; reflections ripple on the pavement. Soft blue streetlight, natural motion, cinematic realism."

Avoid a full screenplay in one prompt. Multiple scene changes, competing camera directions, or instructions like "cut to" often lead to unstable images. Use separate renders for separate shots and edit them afterward.

## Iterate in small steps

Start with 25 frames and the default 704×480 size; test composition before trying longer or larger shots. These are suggestions, not limits. Hold the seed fixed while adjusting one thing at a time. For image-to-video, choose a sharp reference frame with a clear subject, ample space for motion, and an aspect ratio close to the output. Describe **how the still changes**, not merely what it shows.

Use the negative prompt for *specific* problems (for example "watermark, warped hands, flickering background"). Do not write a long contradictory list. CFG 3 is a good starting point; too much guidance may cause oversaturation, rigidity, or artifacts. Negative prompts in this studio run through CFG one-stage mode, **not** a faster distilled mode that ignores normal CFG.

## Give voice the same care as image

For a narrated scene, type a short script that fits the clip's duration (roughly 2 seconds for 49 frames at 24 fps). With no sample, CSM speaks it in its default voice. To clone a specific speaker instead, record them close to the microphone in a quiet room; trim to 5–15 seconds, avoid music and overlapping voices, and type the actual words in the sample. Without the optional Lip-sync checkbox, speech is layered as a voiceover and does not animate lips. Clone only your own voice or a voice you have explicit permission to use.

For a visible speaking face, **Lip-sync** runs a separate experimental LTX-2.3 LipDub pass after producing default or cloned narration. Use a front-facing person or character and a short script that fits the shot; a fox sample or an off-screen narrator is not a useful test. LipDub requires a gated LoRA, additional weights, and substantial disk space; it may change the subject's face. See [model setup and license requirements](MODELS.md#optional-lip-sync). This path has not been end-to-end validated on a 24 GB Mac.

## When a render goes wrong

- Out of memory: close heavy apps, switch to q4, shorten to 25 frames; the engine uses `--low-ram`.
- Missing command or runtime: run `bash scripts/install-video.sh`; for narration also run `uv sync --python cpython-3.12-macos-aarch64 --extra voice`.
- Poor motion: simplify the prompt and give the subject one specific movement.
- Voice sounds off: improve the recording and transcript; sample quality matters more than prompt complexity.
- Long first render: weights download before generation; check disk space and network.

Sources: [LTX-2 MLX runtime](https://github.com/dgrauet/ltx-2-mlx), [MLX Audio voice cloning](https://github.com/Blaizzy/mlx-audio/blob/main/docs/guides/voice-cloning.md).
