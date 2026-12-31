# Nimbus — Project Workflow & Maintenance Rules

Local macOS web app (Python 3.12+ stdlib, zero third-party Python/JS packages, no build step) that queues Blender renders on a user's own paid Google Colab GPU via `google-colab-cli`.

## Fast Dev & Verification Loop

- **Unit tests (offline, never touches Colab):** `python3 -m unittest discover -s tests`
- **All-in-one health check (local tools + unit tests):** `python3 check.py`
- **Online link & CLI contract check (zero GPU cost):** `python3 check.py --online`
- **Simulated UI/queue run (no Colab, no units):** `FARM_SIMULATE=1 python3 run.py`
- **Rebuild macOS menu bar app:** `./make-app.sh`
- **Blender settings check (no render):** see header of `tests/blender_controls.py` and `tests/blender_job.py`

## Engineering Rules

- **Keep zero dependencies:** Mac-side server (`farm/`) and UI (`web/`) stay pure Python stdlib + vanilla HTML/CSS/JS. No bundler, no `requirements.txt`.
- **Never touch real Colab in unit tests** and never commit `data/`, `data-simulated/`, `Nimbus.app/`, or `design/`.
- **Keep Colab ToS-safe:** bind only to `127.0.0.1`, require the user's own paid Colab account (`units > reserve_units`), and always preserve the idle shutdown watchdog (`beat()` / `runtime.unassign()` in `farm/remote.py`).
- **Always note maintenance impact:** Whenever you change any pinned external tool, CLI regex, URL, hash, GPU rate, or Blender property, update the table below and `docs/MAINTENANCE.md` in the same PR.

## External Tool Maintenance Map

| Tool / Dependency | Where Pinned / Used | What Breaks | Fast Fix / Check |
|---|---|---|---|
| `google-colab-cli` (`v0.8.1`) | `farm/colab.py` (`_sessions`, `account`, `open`, `_run`) | CLI output/error regexes or subcommand flags change | `python3 check.py --online` → update regexes & `tests/test_colab.py` |
| Blender Linux tarball | `farm/remote.py` (`INSTALL`: `5.2.6` + SHA-256) | New `.blend` versions or upstream URL changes | Update version + SHA-256 in `farm/remote.py`, run `python3 check.py --online` |
| Blender `bpy` API | `farm/controls.py`, `farm/blender_job.py`, `farm/scene.py`, `farm/preview.py` | Renamed render/Cycles/EEVEE properties | Run `tests/blender_controls.py` & `tests/blender_job.py` with target Blender |
| Colab NVIDIA / EGL / OptiX | `farm/remote.py` (`EEVEE`), `farm/blender_job.py` (`FETCH_WEIGHTS`) | Ubuntu apt repo drops matching `libnvidia-gl-*` for Colab's driver | Test 1 Cycles + 1 EEVEE frame on Colab |
| Colab GPU tiers & rates | `farm/jobs.py` (`GPUS`, `RATE`) | Retired GPUs or changed compute-unit burn rates | Update `GPUS` in `farm/jobs.py` & `docs/API.md` |
| Practical-RIFE 4.25 weights | `farm/inbetween.py` (`URL`, `SHA256`) | Third-party GitHub release moves | `python3 check.py --online` → update URL + SHA-256 |
| Local macOS tools | `make-app.sh`, `farm/preview.py`, `farm/jobs.py` | macOS `sandbox-exec`, `swiftc`, `/Applications/Blender.app`, `ffmpeg` | `python3 check.py` + `./make-app.sh` |

Full upgrade playbooks live in `docs/MAINTENANCE.md`.
