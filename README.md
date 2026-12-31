# Nimbus

Render Blender animations on your own Google Colab GPU, from a local app on your Mac.

Drop in a packed `.blend`, test five frames, check the estimated time and compute units, then queue the full render. Finished frames are saved to your Mac as they arrive.

> **Requires** macOS, Python 3.12+, Blender 5.2, `ffmpeg`, and paid Colab compute units. Tested on Apple Silicon.

## Features

- **Test before you spend.** Render five frames to estimate total time and compute units.
- **Cycles, EEVEE, and Workbench**, with render settings read directly from your `.blend`.
- **Free local previews.** Workbench frame and range previews run locally on your Mac.
- **Resumable jobs.** Retries render only missing frames, and matching frames from earlier full jobs are reused.
- **Spending controls.** Set a compute-unit reserve and an idle shutdown timeout.
- **Optional interpolation.** Render every second frame and generate the in-betweens with Practical-RIFE 4.25 (fast motion and fine detail can still smear).

## Install

1. Install [Blender 5.2](https://www.blender.org/download/) in `/Applications` (or set `FARM_BLENDER` to its executable path).
2. Install the tools with [Homebrew](https://brew.sh):

   ```sh
   brew install python ffmpeg uv
   uv tool install google-colab-cli   # tested with v0.8.1
   colab usage                        # sign in with your Google account
   ```

3. Clone and start Nimbus:

   ```sh
   git clone https://github.com/MrBunUniverse/Nimbus.git
   cd Nimbus
   python3 run.py
   ```

4. Open http://127.0.0.1:8420

**Optional Mac app:** Run `xcode-select --install` if needed, then `./make-app.sh` to build `Nimbus.app` (rebuild if you move the folder). **Dropping a `.blend` on the menu bar icon starts a full render immediately and spends compute units.**

**Try it without Colab:** `FARM_SIMULATE=1 python3 run.py`. The GPU is simulated and spends no units; local Blender and `ffmpeg` are still needed to inspect files and assemble videos.

## First render

1. In Blender, choose **File → External Data → Pack Resources**, then save.
2. Drop the `.blend` into Nimbus.
3. Choose an engine and GPU, then run a 5-frame test.
4. Check the frames and unit estimate, then start the full render.

See the [usage guide](docs/USAGE.md) for the timeline, keyboard shortcuts, local previews, early drafts, interpolation limits, and performance readings.

## Cost and shutdown

Renders use your own paid Colab compute units. Buy units first: [Colab restricts some uses, including web interfaces, on free runtimes](https://research.google.com/colaboratory/faq.html). Estimates are approximate.

- The GPU starts with the first job and turns off after your idle time, at your unit reserve, or when you press **Stop GPU**.
- If your Mac sleeps or goes offline, Colab is set to shut down after about 10 minutes, or up to an hour around large uploads. The job resumes from its last saved frame.
- If no GPU is free, the job waits and retries every 5 minutes.
- Nimbus only ever stops the Colab session named `renderfarm`. Don't use that name for your own sessions.

## Security and privacy

- Your `.blend` is uploaded to your own Colab runtime.
- Open only `.blend` files you trust. Embedded scripts stay disabled and local Blender file writes are sandboxed, but Blender can still read files and use the network.
- The server listens only on `127.0.0.1` with no password, so other users on the same Mac can reach it.
- The Colab CLI stores local session history, which can include draft JPEGs and up to 4 MiB of inline frame archives per render attempt.
- See [SECURITY.md](SECURITY.md) for reporting vulnerabilities.

## Development

```sh
python3 check.py            # local tools and unit tests (offline, ~45s)
python3 check.py --online   # also checks pinned downloads and Colab CLI format (free, no GPU)
```

The Mac app and server use no third-party Python or JavaScript packages and have no build step.

- Jobs and frames are stored in `data/` (`data-simulated/` in simulation mode).
- Local Blender settings check (no rendering): see the top of `tests/blender_controls.py` and `tests/blender_job.py`.
- Docs: [Usage](docs/USAGE.md) · [Maintenance](docs/MAINTENANCE.md) · [Internal API](docs/API.md)

## License

[MIT](LICENSE). Scripts that run inside Blender (`import bpy`) may be subject to the GNU GPL when combined with Blender.

Nimbus is not affiliated with or endorsed by Google or the Blender Foundation.
