# Frameforge endpoints (Mac-only UI)

This branch's browser UI runs at **http://127.0.0.1:8000** on the host Mac,
or `http://<mac-ip>:8000` from another device on its network. It binds to
`0.0.0.0` and has no authentication; use a trusted network. Open
[/docs](http://127.0.0.1:8000/docs) for the live, interactive FastAPI API
reference, or [/openapi.json](http://127.0.0.1:8000/openapi.json) for its
machine-readable schema. The A100 app is a separate server at `:8001`
with separate jobs and files.

## Browser pages

- `GET /` opens the render studio. Submit a prompt here to generate a shot.
- `GET /stitch` opens the Cut Room. Add finished jobs or uploaded MP4/MOV
  files, reorder them, then stitch. See [usage steps](STITCHING.md).
- `GET /docs/API.md` (this file) and `GET /docs/STITCHING.md` serve
  human-readable guides.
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
- `GET /api/clips` lists completed videos **saved in this Mac-only workspace**,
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
  http://127.0.0.1:8000/api/stitches
```

Replace the placeholder with a full 32-character ID from `/api/clips`.
Completed files stay at `.data/<job-id>/video.mp4` (or `final.mp4` for a
render with narration); uploaded stitch sources are under
`.data/<stitch-id>/sources/`. You can see the absolute location in the Cut
Room after completion.

## Separate A100 service

The optional A100 branch has a separate UI and API at `:8001`; it is not
connected to this Mac-only job list. To stitch an A100 clip here, download
its MP4 from the A100 UI and add it as a file. Stitching uses FFmpeg locally
and needs neither model weights nor an A100 tunnel.
