# Using Nimbus

## Engines & GPU setup

Drop a packed `.blend` into Nimbus. Under **Render → Quality**, choose **Cycles**, **EEVEE**, or **Workbench** and test five frames. Switch engines and test again to compare the same scene. Each job keeps its engine; new uploads start with the file's saved engine when supported (older uploads default to Cycles).

- **Cycles** denoises on the GPU unless you turn denoising off.
- **EEVEE and Workbench** use headless OpenGL. On first use per session, Nimbus extracts the matching NVIDIA graphics package under `/content/farm/gl` on Colab. The first frame can take over a minute. If compatible libraries are unavailable on the VM, switch to Cycles.

## Timeline, previews, and shortcuts

With a file loaded, the timeline under the viewer sets the first and last frame to render: drag the blue handles, type a frame number, or move the playhead and press **Set in** or **Set out**.

- **Preview → Frame:** Renders the current frame in Workbench using Blender on your Mac (no Colab units; compositing and the sequencer are omitted).
- **Preview → In–Out:** Renders every frame from In to Out locally at up to 360p. You can scrub while the preview builds. If you move In or Out and build again, only the new frames are drawn. GPU renders also reuse matching frames from earlier full jobs of the same file with identical settings (5-frame tests always render fresh).
- **Play:** Loops In to Out without sound; the green line marks ready frames.
- **Shortcuts:** `Space` plays/pauses, `I` and `O` set In and Out, Left/Right arrows step one frame, `Esc` exits full screen.
- **Render → Frame / In–Out / Full video:** Renders on the Colab GPU with the chosen engine.
- Local Blender runs inside a macOS sandbox that allows writes only to the preview's temporary folder.

## Workspace & early previews

- Drag the edge of either side panel to resize it, or double-click the edge to reset it.
- Toggle **Jobs** to browse the queue and history, and **Settings** to edit the next job. Selecting a previous render keeps your current draft intact; choose **Use these settings** to load its settings.
- **Render → Quality → Early preview** (enable before submitting) renders small 1-sample and (above 8 samples) 8-sample drafts before the first final frame. Drafts take extra GPU time and are separate images, so compositing, transparency, noise, and detail can differ from the final PNG.
- **Cancel and adjust** keeps completed frames and opens the settings for a new job. Pause the queue first if other jobs should wait.

## Render half, interpolate

Under **Render → Video** (off by default), **Render half, interpolate** reduces compute units on full renders:

- Blender renders every second frame and [Practical-RIFE 4.25](https://github.com/hzwer/Practical-RIFE) (MIT, ~25 MB, downloaded on Colab and SHA-256 verified) generates the frames between on the same GPU.
- FPS and motion blur are unchanged, rendered frames are untouched, and frames on either side of a camera cut (timeline markers or a keyframed jump) are rendered normally.
- Transparent, 16-bit, black-and-white, stamped, and sequencer outputs are always rendered in full (the job notes why).
- Fast-changing frames are rendered by Blender instead of interpolated. Rain, particles, fine lines, and some fast motion can still smear—to keep a section fully rendered, render that range with interpolation off first, and a subsequent half render will copy those frames. Any frame the model cannot generate is rendered normally.

## Colab performance & transfers

During a render, **Colab performance** shows GPU/CPU load, memory and disk use, Blender disk I/O, and transfer rates. Readings arrive with frame checks (typically every few seconds; slow transfers can delay the next reading). Upload and download rates are averages for completed transfers.

Small frame batches can travel inline with the frame-check reply. The Colab CLI saves command output in local session history, including draft JPEGs and up to 4 MiB of encoded inline archives per render attempt. Larger batches use normal downloads. Nimbus deletes remote frames only after your Mac confirms saving them.

## Mac menu bar app

Run `./make-app.sh` to build `Nimbus.app`. Opening it starts the server if needed, opens the web UI, and shows render progress in the menu bar.

- **Drop a `.blend` on the menu bar icon** to start a full render immediately (uses compute units) with the file's saved engine, frames, and resolution on your last-used GPU.
- **Show in Dock** hides or shows the Dock icon.
- Quitting `Nimbus.app` leaves the server and any active renders running.
- Rebuild `Nimbus.app` with `./make-app.sh` if you move the Nimbus folder.
