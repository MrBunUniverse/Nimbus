"""Read a .blend's settings with local Blender. It never renders. Also runs inside Blender (bottom part)."""
import json, os, subprocess, sys

BLENDER = os.environ.get("FARM_BLENDER", "/Applications/Blender.app/Contents/MacOS/Blender")
MAGIC = (b"BLENDER", b"\x28\xb5\x2f\xfd", b"\x1f\x8b")  # plain, zstd, gzip


def sandboxed(*writable):
    """A command prefix that stops Blender writing anywhere else. Scripts off is not enough: a file's
    fluid cache can write to any folder just by being opened."""
    if sys.platform != "darwin":
        return []
    allow = "".join(f"(subpath {json.dumps(os.path.realpath(p))})" for p in writable)
    return ["/usr/bin/sandbox-exec", "-p", f'(version 1)(allow default)(deny file-write*)(allow file-write* (literal "/dev/null"){allow})']


def read_scene(path):
    with open(path, "rb") as f:
        if not f.read(7).startswith(MAGIC):
            raise ValueError("This is not a Blender file.")
    if not os.path.exists(BLENDER):
        raise ValueError("Blender was not found on this Mac.")
    try:
        # scripts inside the file stay off: an uploaded .blend is untrusted
        p = subprocess.run([*sandboxed(), BLENDER, "-b", "--factory-startup", "--disable-autoexec", path, "--python-exit-code", "1", "-P", __file__],
                           capture_output=True, text=True, timeout=180)
    except subprocess.TimeoutExpired:
        raise ValueError("Blender took too long to read this file.")
    for line in p.stdout.splitlines():
        if line.startswith("FARM_SCENE "):
            return json.loads(line[11:])
    raise ValueError("Blender could not read this file.")


def _inside_blender():
    import bpy
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from controls import describe
    s = bpy.context.scene; r = s.render; c = s.cycles
    warn = []
    loose = [i.name for i in bpy.data.images if i.users and i.source in {"FILE", "SEQUENCE", "MOVIE", "TILED"} and not i.packed_file and not len(i.packed_files)]
    loose += [f.name for f in bpy.data.fonts if f.users and f.filepath != "<builtin>" and not f.packed_file]
    if loose:
        warn.append(f"{len(loose)} external file(s) are not packed and may be missing: {', '.join(loose[:5])}{' and more' if len(loose) > 5 else ''}. In Blender use File > External Data > Pack Resources.")
    if len(bpy.data.libraries):
        warn.append("This file links to other .blend files. They will not be uploaded.")
    if not s.camera:
        warn.append("This scene has no active camera.")
    if r.engine not in ("CYCLES", "BLENDER_EEVEE", "BLENDER_WORKBENCH"):
        warn.append("This engine is unavailable. Nimbus defaults to Cycles for this scene.")
    pct = r.resolution_percentage
    scene = dict(engine={"BLENDER_EEVEE": "EEVEE", "BLENDER_WORKBENCH": "WORKBENCH"}.get(r.engine, "CYCLES"), eevee_samples=s.eevee.taa_render_samples,
                 width=r.resolution_x * pct // 100, height=r.resolution_y * pct // 100, samples=c.samples, fps=round(r.fps / r.fps_base, 3),
                 frame_start=s.frame_start, frame_end=s.frame_end, camera=bool(s.camera))
    print("FARM_SCENE " + json.dumps({"scene": scene, "warnings": warn, "controls": describe(s)}), flush=True)


if __name__ == "__main__":
    _inside_blender()
