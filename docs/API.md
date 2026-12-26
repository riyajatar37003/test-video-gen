# Frameforge endpoints (A100 UI)

This branch's browser UI runs at **http://127.0.0.1:8001** on the host Mac,
or `http://<mac-ip>:8001` from another device on its network. It binds to
`0.0.0.0` and has no authentication; use a trusted network. Open
[/docs](http://127.0.0.1:8001/docs) for the live, interactive FastAPI API
reference, or [/openapi.json](http://127.0.0.1:8001/openapi.json) for its
machine-readable schema. The Mac-only app is a separate server at `:8000`
with separate jobs and files.

## Browser pages

- `GET /` opens the render studio. Submit a prompt here to generate a shot.
- `GET /stitch` opens the Cut Room. Add finished jobs or uploaded MP4/MOV
  files, reorder them, then stitch. See [usage steps](STITCHING.md).
- `GET /docs/API.md` (this file), `GET /docs/STITCHING.md`, and
  `GET /docs/A100.md` serve human-readable guides.
- `GET /static/{filename}` serves the UI's JavaScript and CSS (not arbitrary
  local files).

## Video and Cut Room API

- `GET /api/models` lists available video/voice models and LipDub metadata.
- `POST /api/jobs` accepts a multipart render request (prompt, model, frame
  count, dimensions, seed, optional image and narration). It returns a job ID.
- `GET /api/jobs/{job_id}` returns status, stage, recent logs, and, once
  complete, the video URL and absolute output file path. The UI polls it every
  two seconds. Refreshing a completed job link is safe.
- `GET /api/jobs/{job_id}/video` downloads a completed MP4.
- `GET /api/jobs/{job_id}/audio` downloads the narration WAV if that job has
  one.
- `GET /api/clips` lists completed videos **saved in this A100 workspace**,
  newest first. Each entry has its full ID, model, duration, preview/download
  URL and absolute local path. The Cut Room calls this to populate its selector.
- `POST /api/stitches` accepts multipart form fields `clips` (an ordered JSON
  array of `{"job":"<full-id>"}` and/or `{"upload":0}` entries) and `files`
  (zero-based uploaded MP4/MOVs). It returns a new job ID. The Cut Room
  polls `/api/jobs/{job_id}` and downloads `/api/jobs/{job_id}/video`.

For example, to join one saved shot with a file **without opening the UI**:

```bash
curl -F 'clips=[{"job":"FULL_COMPLETED_JOB_ID"},{"upload":0}]' \
  -F 'files=@/absolute/path/to/next.mp4' \
  http://127.0.0.1:8001/api/stitches
```

Replace the placeholder with a full 32-character ID from `/api/clips`.
Completed files stay at `.data/<job-id>/video.mp4` (or `final.mp4` for a
render with narration); uploaded stitch sources are under
`.data/<stitch-id>/sources/`. You can see the absolute location in the Cut
Room after completion.

## A100 worker (only when generating on the GPU)

The A100 UI's video client connects to `FRAMEFORGE_A100_URL`, usually
`http://127.0.0.1:8800` through the toolkit tunnel. The worker has its own
`GET /health`, `POST /jobs`, `GET /jobs/{job_id}`, and
`GET /jobs/{job_id}/video`. These are **not** the browser's `:8001` API.
Workers started from this version advertise `"max_frames": null` and
`"custom_resolution": true` in `/health` (no app-imposed shot-length or
resolution ceiling). Older workers may report 241, or omit the frame field and
reject lengths above 97 frames; they also enforce the old 704×480 pixel-area
preset. The local client checks capabilities before submitting a request the
worker would reject.
Stitching never calls the worker and does not require a tunnel or GPU job.
