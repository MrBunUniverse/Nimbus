"""One Workbench picture of one frame, made by Blender on this Mac: no Colab, no units. Also runs inside Blender (bottom part)."""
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
    s.frame_set(spec["frame"])
    r.filepath = out
    bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    _inside_blender()
