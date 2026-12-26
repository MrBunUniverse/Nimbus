"""Runs inside Blender on the Colab machine: applies a job's settings and renders its frames. Never run it on the Mac."""
import bisect, json, math, os, re, subprocess, sys, time

WEIGHTS = "/usr/share/nvidia/nvoptix.bin"
# Colab has the OptiX libraries but not the denoiser's weights. They ship in the driver's graphics package.
FETCH_WEIGHTS = """set -e
D=$(nvidia-smi --query-gpu=driver_version --format=csv,noheader | head -1)
pkg=libnvidia-gl-${D%%.*}
ver=$(apt-cache madison "$pkg" | awk -v d="$D-" 'index($3,d)==1 {print $3;exit}')
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp" && apt-get download "$pkg=$ver" && dpkg-deb --fsys-tarfile ./*.deb | tar -x -C / ./usr/share/nvidia/nvoptix.bin
"""


def prepare(s, spec):
    """Set up the scene. Returns output number -> scene time."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from controls import apply
    r = s.render; r.engine = {"EEVEE": "BLENDER_EEVEE", "WORKBENCH": "BLENDER_WORKBENCH"}.get(spec.get("engine"), "CYCLES"); image = r.image_settings
    if hasattr(image, "media_type"): image.media_type = "IMAGE"
    image.file_format = "PNG"; r.use_file_extension = True
    if spec["samples"]:
        if r.engine == "BLENDER_EEVEE": s.eevee.taa_render_samples = spec["samples"]
        else: s.cycles.samples = spec["samples"]
    if spec["height"]: r.resolution_x, r.resolution_y, r.resolution_percentage = spec["width"], spec["height"], 100
    apply(s, spec["changes"])
    # another fps keeps the length and the motion: frames fall between the saved ones
    step = (r.fps / r.fps_base) / spec["fps"] if spec["fps"] else 1
    if step != 1: r.motion_blur_shutter *= step
    return lambda n: min(spec["frame_start"] + (n - 1) * step, spec["frame_end"])


def use_gpu(bpy, s, changes):
    p = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA"):
        try: p.compute_device_type = kind; p.get_devices()
        except Exception: continue
        if any(d.type == kind for d in p.devices): break
    else: sys.exit("Error: Blender found no GPU on this machine.")     # the CPU would burn units for hours
    for d in p.devices: d.use = d.type == kind
    s.cycles.device = "GPU"
    if s.cycles.use_denoising and s.cycles.denoiser == "OPTIX" and not os.path.exists(WEIGHTS):
        if subprocess.run(["bash", "-c", FETCH_WEIGHTS]).returncode:
            sys.exit("Error: The OptiX denoiser could not be set up. Choose OpenImageDenoise.")
    # Files often leave this off, and Colab's 2-thread CPU then spends ~75% of each frame denoising. Same picture on the GPU.
    if "cycles/denoising_use_gpu" not in changes: s.cycles.denoising_use_gpu = True


def anchor(n, total, shot):
    """Is output frame n rendered? Else it is made from n - 1 and n + 1, which this keeps in the same shot and rendered."""
    return n % 2 == 1 or n == total or not shot(n - 1) == shot(n) == shot(n + 1)


def shots(s, at):
    """Output number -> the camera that the timeline markers choose there, so a cut is never blended."""
    marks = sorted((m.frame, m.camera.name) for m in s.timeline_markers if m.camera)
    frames = [f for f, _ in marks]
    return lambda n: marks[max(0, bisect.bisect_right(frames, at(n)) - 1)][1] if marks else None


def why_not_blendable(s):
    """The in-between model takes plain 8-bit colour of one shot. Also drops an alpha channel that would be solid."""
    r = s.render; image = r.image_settings
    if r.film_transparent: return "the background is transparent"
    if image.color_depth != "8": return "the output is not 8-bit"
    if image.color_mode == "BW": return "the output is black and white"
    if r.use_stamp: return "text is stamped on the frames"
    if r.use_sequencer and s.sequence_editor and len(s.sequence_editor.strips): return "the sequencer can cut between shots"
    image.color_mode = "RGB"
    return None


def pose(camera):
    """Where the camera is, where it looks and how wide."""
    m = camera.matrix_world; data = camera.data
    return (tuple(m.translation), tuple(m.col[2][:3]) + tuple(m.col[1][:3]), (getattr(data, "lens", 0), getattr(data, "ortho_scale", 0)))


def jumps(before, at, after):
    """True when the middle pose is not on the way from the one before to the one after: a cut made with keyframes."""
    for a, b, c, floor in zip(before, at, after, (1e-3, 2e-3, .1)):
        if math.dist(b, [(x + y) / 2 for x, y in zip(a, c)]) > .25 * math.dist(a, c) + floor: return True
    return False


def render_frames(bpy, s, spec, at, out):
    tmp = os.path.join(out, "tmp")
    os.makedirs(tmp)
    part = os.path.join(tmp, "frame.png")
    progress = os.path.join(tmp, "progress.json")
    last = 0

    def report(current=None, total=None):
        with open(progress + ".part", "w") as f:
            json.dump(dict(frame=n, draft=draft, current=current, total=total), f)
        os.replace(progress + ".part", progress)

    def stats(message, *_):
        nonlocal last
        match = re.search(r"(?:Sample|Rendering) (\d+)\s*/\s*(\d+)", str(message))
        if match and (match[1] == match[2] or time.monotonic() - last >= .4):
            last = time.monotonic()
            report(*map(int, match.groups()))

    real, keep, pairs, steps, poses = set(spec["frames"]), None, [], spec["frames"], {}
    if spec.get("step"):        # a half job: go through every frame in order, so simulations match a full render
        steps = range(1, min(spec["total"], spec["frames"][-1] + 1) + 1)
        why = why_not_blendable(s)
        if spec.get("half") and why:
            with open(os.path.join(tmp, "note.txt"), "w") as f: f.write(f"Every frame is being rendered, because {why}.")
        elif spec.get("half"):
            shot, total = shots(s, at), spec["total"]
            pairs = [n for n in spec["frames"] if not anchor(n, total, shot)]
            real -= set(pairs)
            keep = os.path.join(os.path.dirname(out), "keep")
            os.makedirs(keep, exist_ok=True)
    first = next((n for n in spec["frames"] if n in real), None)

    bpy.app.handlers.render_stats.append(stats)
    try:
        for n in steps:
            x = at(n); s.frame_set(int(x), subframe=x - int(x))
            if pairs: poses[n] = pose(s.camera)
            if n not in real: continue
            r = s.render
            r.filepath = part
            target, key = (s.cycles, "samples") if r.engine == "CYCLES" else (s.eevee, "taa_render_samples")
            samples, pct = getattr(target, key), r.resolution_percentage
            if n == first and spec.get("preview") and r.engine != "BLENDER_WORKBENCH":    # it has no samples to draft
                # Never publish a draft as a numbered output or change final quality.
                try:
                    r.resolution_percentage = min(pct, max(1, 64000 // max(r.resolution_x, r.resolution_y)))
                    for draft in (1, 8):
                        if draft >= samples and draft != 1: break
                        setattr(target, key, draft)
                        report()
                        bpy.ops.render.render(write_still=True)
                        os.replace(part, os.path.join(tmp, f"draft-{draft}.png"))
                finally:
                    r.resolution_percentage = pct
                    setattr(target, key, samples)
            draft = 0
            report()
            bpy.ops.render.render(write_still=True)
            done = os.path.join(out, f"{n:05d}.png")
            os.replace(part, done)
            if keep: os.link(done, os.path.join(keep, f"{n:05d}.png"))     # stays after the Mac has collected it
    finally:
        bpy.app.handlers.render_stats.remove(stats)
    if pairs:       # one left out here is not made from its neighbours: it is rendered afterwards
        with open(os.path.join(tmp, "pairs.json"), "w") as f: json.dump([n for n in pairs if not jumps(poses[n - 1], poses[n], poses[n + 1])], f)


def main():
    import bpy
    job, out = sys.argv[-2:]
    with open(job) as f: spec = json.load(f)
    s = bpy.context.scene; at = prepare(s, spec)
    if s.render.engine == "CYCLES": use_gpu(bpy, s, spec["changes"])
    else:
        import gpu
        gpu.init()
        if "NVIDIA" not in gpu.platform.vendor_get().upper():
            sys.exit("Error: Blender could not use the NVIDIA GPU. Try Cycles.")
    render_frames(bpy, s, spec, at, out)


if __name__ == "__main__": main()
