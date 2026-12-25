"""Exercise both engines without starting Blender or Colab."""
import json, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace as Object

from farm.blender_job import render_frames


class Preview(unittest.TestCase):
    def test_drafts_are_separate_and_settings_are_restored(self):
        for engine in ("CYCLES", "BLENDER_EEVEE"):
            with self.subTest(engine=engine), tempfile.TemporaryDirectory() as out:
                r = Object(engine=engine, resolution_x=1280, resolution_y=720, resolution_percentage=100)
                s = Object(render=r, cycles=Object(samples=32), eevee=Object(taa_render_samples=32),
                           frame_set=lambda *args, **kwargs: None)
                stats = []
                def render(write_still):
                    count = s.cycles.samples if engine == "CYCLES" else s.eevee.taa_render_samples
                    message = f"Sample {count}/{count}" if engine == "CYCLES" else f"Rendering {count} / {count} samples"
                    stats[0](message, None)
                    Path(r.filepath).write_text(f"{count} {r.resolution_percentage}")
                bpy = Object(app=Object(handlers=Object(render_stats=stats)), ops=Object(render=Object(render=render)))
                render_frames(bpy, s, {"frames": [3, 4], "preview": True}, lambda n: n, out)
                tmp = Path(out, "tmp")
                self.assertEqual((tmp / "draft-1.png").read_text(), "1 50")
                self.assertEqual((tmp / "draft-8.png").read_text(), "8 50")
                self.assertEqual([p.read_text() for p in Path(out).glob("*.png")], ["32 100", "32 100"])
                self.assertEqual(json.loads((tmp / "progress.json").read_text())["frame"], 4)
                self.assertEqual(json.loads((tmp / "progress.json").read_text())["current"], 32)
                self.assertFalse(stats)
