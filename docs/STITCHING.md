# Make longer videos in the Cut Room

1. Open http://127.0.0.1:8001/stitch. Under **Finished Frameforge shot**,
   select a completed video to preview it and see its saved path, then click
   **Add shot**. Repeat, or choose MP4/MOV files from your Mac under
   **Add video clips** (including ten-second videos made elsewhere).
2. Under **02 / The Sequence**, move clips up or down into the desired order.
   Select at least two shots, then click **Stitch my film**.
3. Watch the edit log and preview on the right. Click **Download your film**
   when it is ready. The exact path is shown on screen; files are also saved
   under `/Users/riyaj.atar/Projects/frameforge-a100/.data/<stitch-id>/video.mp4`.
   Refreshing the `?stitch=` link reconnects to a completed cut.

The original Mac-only studio at `:8000` stores its jobs in a different
directory: download those videos first, then add them as files. No GPU worker,
model, or tunnel is needed to assemble clips; FFmpeg runs locally. For routes
and programmatic use, see the [API map](API.md) or the live
[interactive API reference](http://127.0.0.1:8001/docs).

## Plan a sequence rather than one oversized generation

1. Break a longer story into short shots, with one clear action per shot. A
   12-second film can be three four-second shots. Both Mac and A100 accept
   custom lengths, but shorter shots are easier to review and use less memory.
2. Keep aspect ratio, frame size, subject appearance, lighting, motion direction,
   and camera language consistent across adjacent shots. Use the same seed and
   a reference frame when it helps, but neither guarantees continuity.
3. Review each cut before assembling. If the next shot should continue an
   action, try the previous shot's last frame as the new reference image and
   describe the *next* action rather than repeating the first prompt. This
   app's A100 image-to-video path has not been validated for seamless extension:
   hard cuts are reliable editing, not a model-generated continuation.
4. Decide how audio should work across the edit. The cut preserves each clip's
   audio; clips without an audio track become silent in their portion. For
   continuous music or a single long voiceover, add a soundtrack in an editor
   after stitching. Do not rely on short per-shot narration to bridge cuts.

The first clip sets the output size (even width and height for H.264). Later clips are scaled and
letterboxed without cropping. Frame rates are normalized to 24 FPS; output is
H.264/AAC with hard cuts. Re-encoding can take time and lose a little quality,
but is required for reliable assembly of clips with different frame sizes,
frame rates, codecs, or missing audio. The first-clip resolution should be the
highest useful resolution in the edit. There is no app-imposed count, duration
or output-size ceiling; available disk, memory and FFmpeg performance still
matter. Uploads default to 500 MB per file and 2 GB total to protect this
unauthenticated server from filling its disk. Set `FRAMEFORGE_MAX_STITCH_CLIP_BYTES`
and `FRAMEFORGE_MAX_STITCH_UPLOAD_BYTES` before launching the service to change
those byte limits for your machine. Uploads and the final video are saved in
`.data/<stitch-id>/`; leave enough disk space for both the uploads and output.

FFmpeg's [concat demuxer](https://ffmpeg.org/ffmpeg-formats.html#concat)
requires identical stream layouts, codecs, and time bases, so this editor uses
the [concat filter](https://ffmpeg.org/ffmpeg-filters.html#concat) after
normalizing video and audio. For shot conditioning ideas, see
[ComfyUI's LTX-2.3 guide](https://github.com/Comfy-Org/docs/blob/main/tutorials/video/ltx/ltx-2-3.mdx).
