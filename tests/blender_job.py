"""Settings really reach the scene. Opens the file, never renders:
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --disable-autoexec FILE.blend --python-exit-code 1 -P tests/blender_job.py"""
import os, sys
import bpy
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "farm"))
from blender_job import prepare
s = bpy.context.scene; r = s.render; base = r.fps / r.fps_base; shutter = r.motion_blur_shutter
spec = {"samples": 7, "fps": round(base) * 2, "width": 640, "height": 360, "frame_start": 10, "frame_end": 20, "changes": {"cycles/max_bounces": 9, "render/film_transparent": True}}
at = prepare(s, spec)
assert (s.cycles.samples, r.resolution_x, r.resolution_y, r.resolution_percentage) == (7, 640, 360, 100)
assert s.cycles.max_bounces == 9 and r.film_transparent and r.image_settings.file_format == "PNG"
assert [at(n) for n in (1, 2, 3, 22)] == [10, 10.5, 11, 20], [at(n) for n in (1, 2, 3, 22)]
assert abs(r.motion_blur_shutter - shutter / 2) < 1e-6
assert r.engine == "CYCLES"
prepare(s, {**spec, "engine": "EEVEE", "samples": 3, "changes": {}})
assert r.engine == "BLENDER_EEVEE" and s.eevee.taa_render_samples == 3 and s.cycles.samples == 7
prepare(s, {**spec, "engine": "WORKBENCH", "samples": None, "changes": {"workbench/render_aa": "5", "shading/light": "FLAT", "shading/show_shadows": True}})
assert r.engine == "BLENDER_WORKBENCH" and s.display.render_aa == "5" and s.display.shading.light == "FLAT" and s.display.shading.show_shadows
prepare(s, {**spec, "engine": "CYCLES", "samples": None})
assert r.engine == "CYCLES" and s.cycles.samples == 7
print("BLENDER JOB OK")
