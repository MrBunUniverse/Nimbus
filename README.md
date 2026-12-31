# Nimbus

A local web page that queues Blender renders for a Google Colab GPU. Frames are saved on this Mac.

## Setup

Nimbus is made for macOS and has only been tried on an Apple Silicon Mac.

1. Install [Blender](https://www.blender.org/download/) 5.2 in /Applications.
2. With [Homebrew](https://brew.sh): `brew install python ffmpeg uv`. Building the app also needs Apple's command line tools (`xcode-select --install`).
3. `uv tool install google-colab-cli` (tested with `v0.8.1`), then sign in once with `colab usage`, using your own Google account.
4. In this folder, run `./make-app.sh` and open `Nimbus.app`, or run `python3 run.py` and open http://127.0.0.1:8420

**Before you render**

- Renders use your own Colab compute units, which cost money. Buy units first: [Colab restricts some uses, including web interfaces, on free runtimes](https://research.google.com/colaboratory/faq.html).
- Open only .blend files you trust. Scripts inside them stay off, but Blender can still read files and use the network.
- The page has no password, so anyone using this computer can reach it.
- Nimbus is not affiliated with or endorsed by Google or the Blender Foundation.

## Using Nimbus

Drop a packed .blend into Nimbus. Under Render → Quality, choose Cycles, EEVEE or Workbench and test five frames. Switch engines and test again to compare the same scene. Each job keeps its engine. New uploads start with the saved engine when supported. Older uploads default to Cycles.

Cycles denoises on the GPU unless you turn that off. EEVEE and Workbench use headless OpenGL. On first use per session, Nimbus extracts the matching NVIDIA graphics package under /content/farm/gl on Colab. The first frame can take over a minute. If compatible libraries are unavailable, try Cycles.

During a render, **Colab performance** shows GPU and CPU load, memory and disk use, Blender disk activity, and transfer information. Readings arrive with frame checks, typically every few seconds. A slow transfer can delay the next reading. Upload and download rates are averages for completed file transfers.

With a file loaded, the timeline under the viewer sets the first and last frame to render: drag the blue handles, type a number, or move the playhead and press **Set in** or **Set out**. **Preview → Frame** draws the current frame in Workbench with Blender on this Mac, using no units; compositing and the sequencer are left out. **Preview → In–Out** draws every frame from In to Out the same way at up to 360p, so you can scrub the playhead through it, even while it is still building, and Moving In or Out and building again only draws the new frames, and a GPU render copies the frames an earlier job of the same file made with the same settings (tests always render). **Play** loops In to Out without sound; the green line marks the frames that are ready. Keys: Space plays, I and O set In and Out, the arrows step one frame. Press it again after changing settings. **Render → Frame** renders it on the GPU with the chosen engine; the frame has to be between In and Out. **Render → In–Out** renders that range, like **Render full video**. On this Mac, Blender runs in a macOS sandbox that lets it write only to the preview's temporary folder, because a .blend can otherwise write files just by being opened. **Full screen** on the viewer shows just the picture or video; press Esc to leave. Scroll or pinch on a picture to zoom, drag to move it and double-click to reset. **Loop** repeats a finished video.

Drag the edge of either side panel to resize it, or double-click the edge to reset it. The center viewer shows the latest completed image and sample counts when Blender reports them. Toggle **Jobs** to browse the queue and history, and **Settings** to edit the next job. Selecting a previous render keeps your draft intact. Choose **Use these settings** to load its settings. Preferences and render confirmations open inline. For a look before the first final frame, enable **Render → Quality → Early preview** before submitting. Nimbus renders small 1-sample and (above 8 samples) 8-sample drafts. These take extra GPU time. They are separate images, so compositing, transparency, noise and detail can differ from the final PNG. **Cancel and adjust** keeps completed frames and opens the settings for a new job. Pause the queue first if other jobs should wait.

**Render half, interpolate** (under Render → Video, off by default) makes a full render use fewer units. Blender renders every second frame and [Practical-RIFE 4.25](https://github.com/hzwer/Practical-RIFE) (MIT, about 25 MB, fetched on Colab and checked against its hash) makes the ones between on the same GPU. FPS and motion blur are unchanged, rendered frames are not touched, and the frames either side of a camera cut (timeline markers or a keyframed jump) are rendered. Transparent, 16-bit, black and white, stamped and sequencer output is rendered in full, and the job says so. Where the picture changes fast, the frame is rendered instead, so those parts save less. Rain or particles, fine lines and some fast motion can still smear. To keep such a part fully rendered, render its range with the switch off first: the half render then copies those frames. A frame the model cannot make is rendered normally.

Small batches can travel in the same reply as the frame check. The Colab CLI saves command output in local session history, including draft JPEGs and up to 4 MiB of encoded inline archives per render attempt. Larger batches use normal downloads. Nimbus deletes remote frames only after the Mac acknowledges them during collection.

Jobs use real Colab compute units. For a try-out without Colab or units: `FARM_SIMULATE=1 python3 run.py`.

- The GPU starts with the first job and turns off after the idle time in Preferences, at your unit limit, or with **Stop GPU**.
- If this Mac sleeps or goes offline for 10 minutes, Colab turns itself off. The job continues from its last saved frame.
- If no GPU is free, the job waits and tries again every 5 minutes.
- Only the session named `renderfarm` is ever stopped. Yours are left alone.

- Start: `python3 run.py`, then open http://127.0.0.1:8420
- Mac app: `./make-app.sh` builds `Nimbus.app`, which starts the server if needed, opens the page and shows render progress in the menu bar. **Drop a .blend on the menu bar icon to start a full render straight away** (it uses units) with the file's engine, frames and resolution, on the GPU you used last. **Show in Dock** in that menu hides or shows the Dock icon. Quitting the app leaves the server and renders running
- Maintenance & health check: `python3 check.py` (add `--online` to verify pinned URLs and Colab CLI format without starting a GPU). See `docs/MAINTENANCE.md`.
- Tests: `python3 -m unittest discover -s tests` (never touches Colab)
- Settings check on a real file, no rendering: see the top of `tests/blender_controls.py`
- Settings on the Colab side, no rendering: see the top of `tests/blender_job.py`
- Jobs and frames are in `data/`. API: `docs/API.md`

## License

[MIT](LICENSE). Scripts that `import bpy` (`farm/blender_job.py`, `farm/scene.py`, `farm/preview.py`) are subject to the GNU GPL when combined with Blender.
