"""Workbench pictures, one frame or a whole range, made by Blender on this Mac: no Colab, no units. Also runs inside Blender (bottom part)."""
import base64, json, os, subprocess, sys, tempfile


def render_preview(blend, spec):
    """A PNG data URL. `spec` is a job's settings plus width, height and the Blender frame."""
    from .scene import BLENDER, sandboxed
    if not os.path.exists(BLENDER):
        raise ValueError("Blender was not found on this Mac.")
    with tempfile.TemporaryDirectory() as tmp:
        job, out = os.path.join(tmp, "job.json"), os.path.join(tmp, "frame.png")
        with open(job, "w") as f:
            json.dump(spec, f)
        try:
            # scripts inside the file stay off: an uploaded .blend is untrusted
            subprocess.run([*sandboxed(tmp), BLENDER, "-b", "--factory-startup", "--disable-autoexec", blend, "--python-exit-code", "1", "-P", __file__, "--", job, out],
                           capture_output=True, timeout=180)
        except subprocess.TimeoutExpired:
            raise ValueError("Blender took too long to render this frame.")
        if not os.path.exists(out):
            raise ValueError("Blender could not render this frame.")
        with open(out, "rb") as f:
            return "data:image/png;base64," + base64.b64encode(f.read()).decode()


def start_build(blend, spec, out):
    """A Blender that writes `<frame>.jpg` into `out` for every frame from spec["frame"] to spec["last"]. Returns the process."""
    from .scene import BLENDER, sandboxed
    if not os.path.exists(BLENDER):
        raise ValueError("Blender was not found on this Mac.")
    job = os.path.join(out, "job.json")
    with open(job, "w") as f:
        json.dump(spec, f)
    # ponytail: no time limit, a long range is legitimate. The person has Cancel.
    return subprocess.Popen([*sandboxed(out), BLENDER, "-b", "--factory-startup", "--disable-autoexec", blend, "--python-exit-code", "1", "-P", __file__, "--", job, out],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _inside_blender():
    import bpy
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from blender_job import prepare
    job, out = sys.argv[-2:]
    with open(job) as f:
        spec = json.load(f)
    s = bpy.context.scene
    prepare(s, spec)
    r = s.render
    r.use_compositing = r.use_sequencer = r.use_multiview = False     # one picture, from the camera; stereo would write two
    if "last" not in spec:
        s.frame_set(spec["frame"])
        r.filepath = out
        bpy.ops.render.render(write_still=True)
        return
    r.image_settings.file_format = "JPEG"
    s.display.render_aa = "FXAA"    # the cheapest smoothing: a build is for movement, not looks
    part = os.path.join(out, "part.jpg")
    for n in range(spec["frame"], spec["last"] + 1):
        s.frame_set(n)      # also for a frame already made: simulations need every step
        if os.path.exists(os.path.join(out, f"{n}.jpg")): continue
        r.filepath = part
        bpy.ops.render.render(write_still=True)
        os.replace(part, os.path.join(out, f"{n}.jpg"))     # never serve a half-written frame


if __name__ == "__main__":
    _inside_blender()
