# Nimbus API

Local app: Python standard library server on http://127.0.0.1:8420, static page from `web/`. No build step. Internal API; may change without notice.
The page polls `GET /api/state` once a second. Errors are `{"error": "plain sentence"}` with a 4xx/5xx status.

## GET /api/state

During rendering, `performance` holds the latest Colab sample. It is empty when idle. All readings are optional.

- `sampled` is the Mac receipt time in Unix seconds. `resources` includes `cpu` and `gpu` percentages, `ram_used`, `ram_total`, `vram_used`, `vram_total`, `disk_used` and `disk_total` in bytes. Linux Blender process disk rates are `read_MBps` and `write_MBps`.
- `upload_MBps` and `download_MBps` are decimal MB/s for the latest completed file transfer. `pending` counts frames waiting behind the batch, `receiving` counts frames in transit, and `batch` and `inline` describe the previous delivery.
- `progress` includes output `frame`, draft sample target `draft` (0 for final), and nullable sample counts `current` and `total`. Top-level performance fields `draft` and `jpeg` are the latest completed draft's sample target and base64 JPEG.

```json
{
  "mode": "simulated",
  "performance": {},
  "account": {"connected": true, "units": 781.8, "rate": 2.73, "other_sessions": 1},
  "gpu": {"state": "off", "type": null, "since": null, "note": ""},
  "prefs": {"reserve_units": 5, "idle_minutes": 5},
  "gpus": [{"id": "T4", "rate": 1.32, "blurb": "Quick tests"}, {"id": "L4", "rate": 2.73, "blurb": "Recommended"}, {"id": "G4", "rate": null, "blurb": "Heavy scenes"}],
  "disk_free_gb": 16.1,
  "queue_running": true,
  "jobs": []
}
```
`mode`: `simulated` (no real GPU, show it honestly) or `colab`. `gpu.state`: `off starting ready busy stopping error`.
`since` and all times are unix seconds. `rate` is units per hour, null = unknown. `account.units` may be null.

### Job (jobs are in queue order; finished ones stay in the list)
```json
{
  "id": "a1b2c3", "name": "Demo scene", "file": "Demo.blend", "file_id": "f1", "kind": "full",
  "status": "rendering", "note": "Rendering frame 412",
  "settings": {"engine": "CYCLES", "gpu": "L4", "height": 1080, "samples": 64, "fps": 24, "frame_start": 1, "frame_end": 1945,
               "changes": {"cycles/max_bounces": 8, "view/look": "Medium Contrast"}, "video": true},
  "width": 1920, "height": 1080,
  "frames_total": 1945, "frames_done": 412, "sec_per_frame": 4.9, "eta_s": 7511,
  "units_used": 1.5, "units_left_est": 5.7, "seconds": 0,
  "latest": "/api/jobs/a1b2c3/frames/412.png", "frame_numbers": null, "video": null,
  "output_dir": "/Users/.../data/output/...", "created": 0, "started": 0, "finished": null, "error": null
}
```
`kind`: `test` (5 frames spread over the range) or `full`. A finished test has `estimate: {"seconds": 9500, "units": 7.2}` for the full job, else `estimate` is null.
`seconds` is the time spent working on the job so far, updated when it stops or finishes. Waiting in the queue is not counted.
`diff` lists the settings that differ from the file as `[what, before, after]`. `output_total` is the length of the full render.
`wait` is true while Colab has no free GPU. `step` while `preparing`: 0 getting a GPU, 1 installing Blender, 2 uploading, 3 loading the scene.
`frame_numbers` lists the 5 output frames of a test, null for full (then they are 1..frames_total).
`status`: `queued preparing rendering finishing done failed cancelled`.
`engine` accepts `CYCLES` (default for legacy requests), `EEVEE`, or `WORKBENCH`. New scene metadata includes the default `engine`, Cycles `samples` and `eevee_samples`. The job's `samples` applies to the selected engine.

`settings.preview` defaults to false. Enable it to render separate drafts before the first final frame. It does not invalidate existing output.

`settings.half` defaults to false. On a full job, Blender renders every second frame and Practical-RIFE makes the ones between on the same GPU. `generated` counts them, `frames_total` still counts every frame, and `warning` (only when it happens) says that some were rendered instead. Generated frames are never reused by another job.

null in height/samples/fps = as saved in the .blend. `changes` holds only the controls that differ from the file (see Controls).

## Actions (JSON body, all return the new state unless noted)
| Call | Body / result |
|---|---|
| `POST /api/files?name=Scene.blend` | raw file bytes. Returns a File (below). Reads the scene with local Blender, takes a few seconds |
| `GET /api/files/{file_id}` | the same File again, for "edit settings" on a job (`job.file_id`) or after a page reload. 404 when gone |
| `POST /api/jobs` | `{file_id, name, kind, settings}` |
| `POST /api/jobs/{id}/cancel` | stops it, finished frames are kept |
| `POST /api/jobs/{id}/retry` | failed/cancelled job continues with only the missing frames |
| `POST /api/jobs/{id}/full` | turns a finished test into a full job with the same settings, optional `{"name"}` |
| `POST /api/jobs/{id}/move` | `{"by": -1}` or `{"by": 1}`, queued jobs only |
| `POST /api/jobs/{id}/remove` | off the list, files on disk are kept |
| `POST /api/jobs/{id}/restore` | puts a removed job back in its place, until the app closes |
| `POST /api/jobs/{id}/rename` | `{"name": "Night version"}` |
| `POST /api/jobs/{id}/update` | `{"settings": {...}}`, queued jobs only. Finished frames are kept only when just the GPU or `video` changed |
| `POST /api/jobs/{id}/reveal` | shows the output folder in Finder |
| `POST /api/queue` | `{"running": false}` pauses after the current job |
| `POST /api/gpu/stop` | stops the GPU now, active job goes back to queued |
| `POST /api/build` | `{"file_id": "…", "settings": {…}}` starts a Workbench preview of the settings' first to last frame, at most 360p and 10,000 frames, replacing any earlier one |
| `GET /api/build` | `{"id", "file_id", "first", "last", "done", "running", "error"}`, or `{}` |
| `GET /api/build/<id>/<frame>.jpg` | One built frame; frames `first` to `first + done - 1` are ready |
| `POST /api/build/cancel` | Stops the build and keeps the frames already made |
| `POST /api/preview` | `{"file_id": "…", "frame": 12, "settings": {…}}` returns `{"image": "data:image/png;base64,…"}`: one Workbench frame rendered on this Mac, at most 720p |
| `POST /api/prefs` | `{"reserve_units": 5, "idle_minutes": 5}` |
| `GET /api/jobs/{id}/frames/{n}.png` | one frame |
| `GET /api/jobs/{id}/video` | the MP4 (supports range requests) |

### File
```json
{"file_id": "f1", "name": "Scene.blend", "size": 16662230,
 "scene": {"width": 1440, "height": 810, "samples": 16, "fps": 24, "frame_start": 1, "frame_end": 1945, "camera": true},
 "warnings": ["2 textures are not packed: wood.png, logo.png"],
 "controls": []}
```

### Controls
Read from the file by Blender, so every .blend has its own list (often hundreds of items for a multi-light scene, most of them per camera and per light).
```json
[{"id": "light-paths", "label": "Light paths", "sections": [
   {"label": "Bounces", "show": null, "items": [
     {"id": "cycles/max_bounces", "label": "Total", "help": "Total maximum number of bounces", "type": "int", "value": 3,
      "min": 0, "max": 1024, "soft_min": 0, "soft_max": 1024, "unit": null, "animated": false}]}]}]
```
- `type`: `bool`, `int`, `float` (has `digits`), `enum` (has `options: [{value, label, help}]`), `color` (`#rrggbb`, lower case).
- `value` is what the .blend has. `min`/`max` are hard limits, null = none. `soft_*` is a sensible slider range, null = none.
- `needs: {id, value}` on an item: useful only while that other control has that value (else show it disabled). It can chain.
- `show: {id, value}` on a section: hide the section unless that control has that value (camera sections follow the active camera).
- `animated: true`: keyframes control it, so it cannot be changed (the server refuses it).
- Send `settings.changes` as `{id: value}`. The server checks ids, types and limits and drops values equal to the saved ones.
