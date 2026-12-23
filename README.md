# Render Farm

A local web page that queues Blender renders for a Google Colab GPU. Frames are saved on this Mac.

**Right now the GPU is simulated.** The Colab connection is not built yet.

- Start: `python3 run.py`, then open http://127.0.0.1:8420
- Tests: `python3 -m unittest tests.test_farm` (never touches Colab)
- Settings check on a real file, no rendering: see the top of `tests/blender_controls.py`
- Needs: Python 3.12+, Blender in /Applications (reads scene settings, never renders), `ffmpeg` for the MP4
- Jobs and frames are in `data/`. API: `docs/API.md`
