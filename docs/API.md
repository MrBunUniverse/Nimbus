# Render Farm API

Local app: Python standard library server on http://127.0.0.1:8420, static page from `web/`. No build step.
The page polls `GET /api/state` once a second. Errors are `{"error": "plain sentence"}` with a 4xx/5xx status.

## GET /api/state
```json
{
  "mode": "simulated",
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
  "id": "a1b2c3", "name": "FibeMini v13", "file": "FibeMini_v13.blend", "file_id": "f1", "kind": "full",
  "status": "rendering", "note": "Rendering frame 412",
  "settings": {"gpu": "L4", "height": 1080, "samples": 64, "fps": 24, "frame_start": 1, "frame_end": 1945,
               "bounces": {"total": null, "diffuse": null, "glossy": null, "transmission": null, "transparent": null}, "video": true},
  "width": 1920, "height": 1080,
  "frames_total": 1945, "frames_done": 412, "sec_per_frame": 4.9, "eta_s": 7511,
  "units_used": 1.5, "units_left_est": 5.7,
  "latest": "/api/jobs/a1b2c3/frames/412.png", "frame_numbers": null, "video": null,
  "output_dir": "/Users/.../data/output/...", "created": 0, "started": 0, "finished": null, "error": null
}
```
`kind`: `test` (5 frames spread over the range) or `full`. A finished test has `estimate: {"seconds": 9500, "units": 7.2}` for the full job, else `estimate` is null.
`frame_numbers` lists the 5 output frames of a test, null for full (then they are 1..frames_total).
`status`: `queued preparing rendering finishing done failed cancelled`.
null in height/samples/fps/bounces = as saved in the .blend.

## Actions (JSON body, all return the new state unless noted)
| Call | Body / result |
|---|---|
| `POST /api/files?name=Scene.blend` | raw file bytes. Returns a File (below). Reads the scene with local Blender, takes a few seconds |
| `POST /api/jobs` | `{file_id, name, kind, settings}` |
| `POST /api/jobs/{id}/cancel` | stops it, finished frames are kept |
| `POST /api/jobs/{id}/retry` | failed/cancelled job continues with only the missing frames |
| `POST /api/jobs/{id}/full` | turns a finished test into a full job with the same settings |
| `POST /api/jobs/{id}/move` | `{"by": -1}` or `{"by": 1}`, queued jobs only |
| `POST /api/jobs/{id}/remove` | off the list, files on disk are kept |
| `POST /api/jobs/{id}/reveal` | shows the output folder in Finder |
| `POST /api/queue` | `{"running": false}` pauses after the current job |
| `POST /api/gpu/stop` | stops the GPU now, active job goes back to queued |
| `POST /api/prefs` | `{"reserve_units": 5, "idle_minutes": 5}` |
| `GET /api/jobs/{id}/frames/{n}.png` | one frame |
| `GET /api/jobs/{id}/video` | the MP4 (supports range requests) |

### File
```json
{"file_id": "f1", "name": "Scene.blend", "size": 16662230,
 "scene": {"width": 1440, "height": 810, "samples": 16, "fps": 24, "frame_start": 1, "frame_end": 1945,
           "bounces": {"total": 3, "diffuse": 2, "glossy": 3, "transmission": 3, "transparent": 3}, "camera": true},
 "warnings": ["2 textures are not packed: wood.png, logo.png"]}
```
