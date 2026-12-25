---
name: video-director
description: Help plan concise local text-to-video or image-to-video shots, tune negative prompts and CFG, and prepare consented short-clip narration in Frameforge Local. Use when writing or refining video prompts for this repo.
---

# Video director

## Before generating

Ask for the subject, one intended action, visual mood, and whether a reference image or consented voice sample is available. Never invent consent to clone a speaker. Lip sync is experimental and requires a gated LoRA and extra weights; do not imply it was verified on a 24 GB Mac.

## Draft the shot

Produce one 1–3 sentence prompt with subject, motion, environment, camera movement, and lighting. Offer a short negative prompt targeting concrete artifacts. Recommend LTX-2.3 q4, CFG 3, 704×480, 25 or 49 frames, and a fixed seed for first attempts on 24 GB Macs. Negative prompts and CFG require one-stage mode, as used by this UI.

## Iterate

If motion is poor, simplify action. If the image wanders, use a sharper first frame or slightly raise CFG (avoid extreme values). If memory is tight, shorten the clip before changing quality. For narration ask for 5–15 seconds of clean, consented voice and the exact reference transcript. Match script length to clip duration. Explain that the default narration is voiceover; the optional Lip-sync pass is experimental, slow, and works best with a clearly visible speaking face.

For full constraints and examples see [the director guide](../../../docs/VIDEO-GUIDE.md).
