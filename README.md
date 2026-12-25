# Nimbus

A local web page that queues Blender renders for a Google Colab GPU. Frames are saved on this Mac.

Drop a packed .blend into Nimbus. Under Render → Quality, choose Cycles or EEVEE and test five frames. Switch engines and test again to compare the same scene. Each job keeps its engine. New uploads start with the saved engine when supported. Older uploads default to Cycles.

EEVEE uses headless OpenGL. On first use per session, Nimbus extracts the matching NVIDIA graphics package under /content/farm/gl on Colab. The first frame can take over a minute. If compatible libraries are unavailable, try Cycles.

Jobs use real Colab compute units. For a try-out without Colab or units: `FARM_SIMULATE=1 python3 run.py`.

- The GPU starts with the first job and turns off after the idle time in Preferences, at your unit limit, or with **Stop GPU**.
- If this Mac sleeps or goes offline for 10 minutes, Colab turns itself off. The job continues from its last saved frame.
- If no GPU is free, the job waits and tries again every 5 minutes.
- Only the session named `renderfarm` is ever stopped. Yours are left alone.

- Start: `python3 run.py`, then open http://127.0.0.1:8420
- Tests: `python3 -m unittest discover -s tests` (never touches Colab)
- Settings check on a real file, no rendering: see the top of `tests/blender_controls.py`
- Needs: `uv tool install google-colab-cli`, signed in once with `colab usage`, Python 3.12+, Blender in /Applications (reads scene settings, never renders), `ffmpeg` for the MP4
- Settings on the Colab side, no rendering: see the top of `tests/blender_job.py`
- Jobs and frames are in `data/`. API: `docs/API.md`
