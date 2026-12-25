"""Runs inside Blender on the Colab machine: applies a job's settings and renders its frames. Never run it on the Mac."""
import json, os, sys


def prepare(s, spec):
    """Set up the scene. Returns output number -> scene time."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from controls import apply
    r = s.render; r.engine = "BLENDER_EEVEE" if spec.get("engine") == "EEVEE" else "CYCLES"; image = r.image_settings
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


def use_gpu(bpy, s):
    p = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA"):
        try: p.compute_device_type = kind; p.get_devices()
        except Exception: continue
        if any(d.type == kind for d in p.devices): break
    else: sys.exit("Error: Blender found no GPU on this machine.")     # the CPU would burn units for hours
    for d in p.devices: d.use = d.type == kind
    s.cycles.device = "GPU"


def main():
    import bpy
    job, out = sys.argv[-2:]
    with open(job) as f: spec = json.load(f)
    s = bpy.context.scene; at = prepare(s, spec)
    if s.render.engine == "CYCLES": use_gpu(bpy, s)
    else:
        import gpu
        gpu.init()
        if "NVIDIA" not in gpu.platform.vendor_get().upper():
            sys.exit("Error: EEVEE could not use the NVIDIA GPU. Try Cycles.")
    os.makedirs(os.path.join(out, "tmp"))
    for n in spec["frames"]:
        x = at(n); s.frame_set(int(x), subframe=x - int(x))
        part = os.path.join(out, "tmp", "frame.png"); s.render.filepath = part
        bpy.ops.render.render(write_still=True)
        os.replace(part, os.path.join(out, f"{n:05d}.png"))      # appears only when complete


if __name__ == "__main__": main()
