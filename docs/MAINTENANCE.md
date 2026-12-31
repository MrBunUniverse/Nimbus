# Maintenance Guide

Nimbus has no Python or JavaScript package dependencies on the Mac, so maintenance is event-driven: only act when an external tool changes.

## Fast Health Checks

```sh
python3 check.py            # Offline: unit tests + local tool presence (~45s, free)
python3 check.py --online   # Online: verifies pinned URLs + Colab CLI format (no GPU started, free)
```

---

## Playbooks by External Tool

### 1. `google-colab-cli` updates
- **Files:** `farm/colab.py`, `tests/test_colab.py`
- **Risk:** Highest. `farm/colab.py` parses stdout from `colab usage`, `colab sessions`, `colab new`, `colab exec`, `colab upload`, `colab download`, and `colab stop`.
- **Check:** Run `python3 check.py --online` after `uv tool upgrade google-colab-cli`.
- **Fix:** Update regexes or flags in `farm/colab.py` and mirror the new sample output in `tests/test_colab.py`.

### 2. Blender releases
- **Files:** `farm/remote.py` (`INSTALL`), `farm/controls.py`, `farm/blender_job.py`, `README.md`
- **Upgrade steps:**
  1. Get the new Linux x64 `.tar.xz` URL and SHA-256 from https://download.blender.org/release/
  2. Update `INSTALL` in `farm/remote.py` and the version note in `README.md`.
  3. Run `python3 check.py --online` to confirm the tarball URL responds `200 OK`.
  4. Run the non-rendering Blender checks listed at the top of `tests/blender_controls.py` and `tests/blender_job.py`.

### 3. Colab VM / NVIDIA driver updates
- **Files:** `farm/remote.py` (`EEVEE`), `farm/blender_job.py` (`FETCH_WEIGHTS`)
- **Symptom:** EEVEE/Workbench fails with `No matching NVIDIA graphics package` or Cycles OptiX denoiser fails.
- **Check:** Render a 1-frame Cycles test and a 1-frame EEVEE test on Colab after a Colab runtime upgrade.

### 4. Colab GPU lineup & compute-unit rates
- **Files:** `farm/jobs.py` (`GPUS`), `docs/API.md`
- **Fix:** Update GPU IDs and hourly rates in `GPUS`, then run `python3 check.py`.

### 5. Practical-RIFE 4.25 weights (`Render half, interpolate`)
- **Files:** `farm/inbetween.py` (`URL`, `SHA256`)
- **Check:** `python3 check.py --online` performs an HTTP `HEAD` check on `URL`. If it returns 404/error, update `URL` and verify `SHA256`.

### 6. macOS / local tools (`Blender`, `ffmpeg`, `swiftc`, `sandbox-exec`)
- **Files:** `make-app.sh`, `farm/preview.py`, `farm/jobs.py`
- **Check:** Run `python3 check.py` and `./make-app.sh` after major macOS or Xcode CLI updates.
