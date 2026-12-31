"""python3 -m unittest -v   (simulated GPU, never touches Colab)"""
import sys, subprocess, http.client, json, os, tempfile, threading, time, unittest
from farm.jobs import BadRequest, Farm, clean_changes, clean_settings, output_total, test_frames as spread
from farm.blender_job import anchor, jumps
from farm.server import make_server
from farm.worker import Simulator, WorkerError

SCENE = {"width": 1440, "height": 810, "samples": 16, "fps": 24, "frame_start": 1, "frame_end": 12, "camera": True}
def ctl(i, t, v, **k): return {"id": i, "label": i, "help": "", "type": t, "value": v, "min": None, "max": None, "animated": False, **k}
CTL = [{"id": "g", "label": "G", "sections": [{"label": "S", "show": None, "items": [ctl("cycles/max_bounces", "int", 3, min=0, max=1024), ctl("view/exposure", "float", 0.25, min=-32, max=32),
       ctl("cycles/use_denoising", "bool", True), ctl("view/look", "enum", "None", options=[{"value": "None"}, {"value": "High"}]), ctl("light/A/color", "color", "#ffffff"), ctl("light/A/energy", "float", 5.0, animated=True)]}]}]
SET = {"gpu": "L4", "height": 1080, "samples": 64, "fps": 24, "frame_start": 1, "frame_end": 12, "changes": {}, "video": True}


class Base(unittest.TestCase):
    speed = 0.02
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(); self.w = Simulator(self.speed, 0.02); self.f = self.make(); self.f.start()
        self.f.add_file("f1", "Scene.blend", 1, {"scene": SCENE, "warnings": [], "controls": CTL})
    def make(self): return Farm(self.dir.name, self.w)
    def tearDown(self): self.f.close(); self.dir.cleanup()
    def add(self, kind="full", **s): self.f.add_job({"file_id": "f1", "name": "A", "kind": kind, "settings": {**SET, **s}}); return self.f.jobs[-1]
    def until(self, fn, what="condition", t=15):
        end = time.time() + t
        while time.time() < end:
            if fn(): return
            time.sleep(0.01)
        self.fail(f"timeout: {what}: {[(j['status'], j['error'], j['note']) for j in self.f.jobs]} {self.f.gpu}")
    def done(self, j, st="done"): self.until(lambda: j["status"] == st, st)


class Queue(Base):
    def test_full_job_makes_every_frame_and_video(self):
        j = self.add(); self.done(j)
        self.assertEqual(j["frames_done"], 12); self.assertEqual(self.f.missing(j), [])
        self.assertGreater(os.path.getsize(os.path.join(self.f.out(j), "video.mp4")), 1000)
        self.assertEqual((j["width"], j["height"]), (1920, 1080))

    def test_half_job_interpolates_and_never_passes_that_off_as_a_render(self):
        j = self.add(half=True); self.done(j)
        self.assertEqual(sorted(j["generated"]), [2, 4, 6, 8, 10])          # the last frame of an even range is rendered
        self.assertEqual(self.f.missing(j), []); self.assertTrue(j["video"])
        self.assertIn(["Render half, interpolate", "Off", "On"], j["diff"])
        real = {n: os.stat(self.f.frame(j, n)).st_mtime_ns for n in (1, 3, 5, 7, 9, 11, 12)}
        k = self.add(); self.done(k)
        self.assertEqual(k["reused"], 7)                                    # only the rendered ones
        self.assertNotIn("generated", k)
        self.assertEqual(real, {n: os.stat(self.f.frame(j, n)).st_mtime_ns for n in real})

    def test_turning_half_off_on_a_waiting_job_keeps_its_renders(self):
        self.f.set_queue(False)
        j = self.add(half=True); folder = self.f.out(j); os.makedirs(folder)
        for n in (1, 2, 3):
            with open(self.f.frame(j, n), "w") as f: f.write("x")
        j["generated"] = [2]
        self.f.act(j["id"], "update", {"settings": {**SET, "half": False}})
        self.assertEqual((self.f.out(j), sorted(os.listdir(folder))), (folder, ["00001.png", "00003.png"]))
        self.assertNotIn("generated", j)

    def test_a_camera_jump_made_with_keyframes_is_not_blended(self):
        at = lambda x, lens=50: ((x, 0, 0), (0, 0, 1, 0, 1, 0), (lens, 0))
        self.assertFalse(jumps(at(0), at(1), at(2)))                # a steady move
        self.assertFalse(jumps(at(0), at(0), at(0)))
        self.assertTrue(jumps(at(0), at(0), at(5)))                 # jumps after the middle frame
        self.assertTrue(jumps(at(0), at(5), at(5)))                 # jumps before it
        self.assertTrue(jumps(at(0), at(0, 85), at(0, 85)))         # a lens cut

    def test_half_only_changes_full_renders(self):
        j = self.add("test", half=True); self.done(j)
        self.assertNotIn("generated", j)
        self.assertAlmostEqual(j["estimate"]["seconds"], j["sec_per_frame"] * 7, delta=1)

    def test_which_frames_are_rendered(self):
        shot = lambda n: "A" if n < 6 else "B"                              # a cut between frames 5 and 6
        self.assertEqual([n for n in range(1, 11) if anchor(n, 10, shot)], [1, 3, 5, 6, 7, 9, 10])
        self.assertEqual([n for n in range(1, 8) if anchor(n, 7, lambda n: None)], [1, 3, 5, 7])

    def test_single_frame_job(self):
        self.f.add_job({"file_id": "f1", "name": "A", "kind": "frame", "frame": SET.get("frame_start", 1) + 2, "settings": SET}); j = self.f.jobs[-1]
        self.assertEqual((j["frames_total"], j["frame_numbers"]), (1, [3]))
        self.until(lambda: j["status"] == "done"); self.assertIsNone(j["video"])
        with self.assertRaises(BadRequest): self.f.add_job({"file_id": "f1", "name": "A", "kind": "frame", "frame": 10**6, "settings": SET})

    def test_test_job_then_full(self):
        j = self.add("test", engine="EEVEE"); self.done(j)
        self.assertEqual(j["frame_numbers"], [1, 4, 7, 9, 12]); self.assertIsNotNone(j["estimate"]); self.assertIsNone(j["video"])
        self.f.act(j["id"], "full", {}); k = self.f.jobs[-1]; self.assertEqual(k["kind"], "full"); self.done(k)

        self.assertEqual(k["settings"]["engine"], "EEVEE")

    def test_legacy_gpu_change_preserves_frames(self):
        self.f.set_queue(False)
        j = self.add()
        folder = self.f.out(j)
        j["settings"].pop("engine")
        j["frames_done"] = 3; self.f.save()
        self.f.close()
        self.f = self.make()
        self.f.start()
        self.f.act(j["id"], "update", {"settings": {**SET, "gpu": "T4"}})
        restored = self.f.job(j["id"])
        self.assertEqual((self.f.out(restored), restored["frames_done"]), (folder, 3))

    def test_engine_switch_keeps_previous_output_separate(self):
        self.f.set_queue(False)
        j = self.add()
        self.assertEqual(j["settings"]["engine"], "CYCLES")
        folder = self.f.out(j)
        self.f.act(j["id"], "update", {"settings": {**SET, "engine": "EEVEE"}})
        self.assertNotEqual(folder, self.f.out(j))
        self.assertIn(["Engine", "CYCLES", "EEVEE"], j["diff"])
        self.f.act(j["id"], "update", {"settings": {**SET, "engine": "WORKBENCH"}})
        self.assertIn(["Engine", "CYCLES", "WORKBENCH"], j["diff"])

    def test_cancel_keeps_frames_and_retry_fills_the_rest(self):
        j = self.add(frame_end=60); self.until(lambda: j["frames_done"] >= 3); self.f.act(j["id"], "cancel", {}); self.done(j, "cancelled")
        kept = {n: os.stat(self.f.frame(j, n)).st_mtime_ns for n in range(1, 4)}
        self.f.act(j["id"], "retry", {}); self.done(j)
        self.assertEqual(kept, {n: os.stat(self.f.frame(j, n)).st_mtime_ns for n in range(1, 4)}); self.assertEqual(j["frames_done"], 60)

    def test_stop_gpu_requeues_pauses_and_turns_off(self):
        j = self.add(frame_end=80); self.until(lambda: j["frames_done"] >= 2); self.f.stop_gpu()
        self.until(lambda: self.f.gpu["state"] == "off"); self.assertEqual(j["status"], "queued"); self.assertFalse(self.f.running); self.assertEqual(self.w.rate, 0)
        worked = j["seconds"]; self.assertGreater(worked, 0); time.sleep(1); self.f.set_queue(True); self.done(j)
        self.assertGreater(j["seconds"], worked); self.assertLess(j["seconds"], j["finished"] - j["started"] - .9)    # the wait is not counted

    def test_waiting_job_can_be_changed(self):
        self.f.set_queue(False); j = self.add(); f = self.f.out(j); act = lambda a, **d: self.f.act(j["id"], a, d)
        self.assertEqual([d[0] for d in j["diff"]], ["Resolution", "Samples"])
        act("update", settings={**SET, "gpu": "T4"}); self.assertEqual(self.f.out(j), f); self.assertIn(["GPU", "L4", "T4"], j["diff"])
        act("update", settings={**SET, "samples": 9, "frame_end": 6, "changes": {"view/look": "High"}}); self.assertNotEqual(self.f.out(j), f); self.assertEqual((j["frames_total"], j["settings"]["samples"]), (6, 9))
        self.assertIn(["S: view/look", "None", "High"], j["diff"]); act("rename", name=" Night "); self.assertEqual(j["name"], "Night")
        with self.assertRaises(BadRequest): act("update", settings={"gpu": "X"})
        k = self.add(); act("remove"); self.assertEqual(self.f.jobs, [k]); act("restore"); self.assertEqual(self.f.jobs, [j, k])
        with self.assertRaises(BadRequest): act("restore")
        self.f.set_queue(True); self.done(k)
        with self.assertRaises(BadRequest): act("update", settings=SET)

    def test_cancel_then_stop_gpu_still_turns_off(self):
        j = self.add(frame_end=80); self.until(lambda: j["frames_done"] >= 2); self.f.act(j["id"], "cancel", {}); self.f.stop_gpu()
        self.until(lambda: self.f.gpu["state"] == "off"); self.assertEqual(j["status"], "cancelled")

    def test_idle_gpu_turns_off(self):
        self.f.set_prefs({"reserve_units": 5, "idle_minutes": 0}); self.done(self.add("test")); self.until(lambda: self.f.gpu["state"] == "off")

    def test_unit_reserve_stops_paid_work(self):
        j = self.add(frame_end=80); self.until(lambda: j["frames_done"] >= 2); self.w.units = 4
        self.until(lambda: self.f.gpu["state"] == "off"); self.assertEqual(j["status"], "queued"); self.assertIn("units left", j["note"]); self.assertFalse(self.f.running)

    def test_no_gpu_keeps_job_waiting(self):
        def no(*a): raise WorkerError("Colab has no L4 free right now.")
        self.w.open = no; j = self.add(); self.until(lambda: self.f.gpu["state"] == "error"); self.until(lambda: not self.f.running)
        self.assertEqual(j["status"], "queued"); self.assertIn("no L4", j["note"])

    def test_failed_job_does_not_block_the_next(self):
        real = self.w.render
        def flaky(job, *a):
            if job["name"] == "bad": raise WorkerError("Broken scene.")
            yield from real(job, *a)
        self.w.render = flaky
        with self.f.cv: a = self.add(); a["name"] = "bad"; b = self.add()
        self.done(a, "failed"); self.assertEqual(a["error"], "Broken scene."); self.done(b)

    def test_gpu_that_will_not_stop_is_reported_not_hidden(self):
        real = self.w.close; self.f.set_prefs({"reserve_units": 5, "idle_minutes": 0})
        def no(): raise WorkerError("No internet.")
        self.w.close = no; self.done(self.add("test")); self.until(lambda: "did not stop" in self.f.gpu["note"]); self.assertEqual(self.f.gpu["state"], "ready"); self.w.close = real

    def test_restart_requeues_but_never_spends_by_itself(self):
        j = self.add(frame_end=80); self.until(lambda: j["frames_done"] >= 2)
        with open(self.f.path) as f: snap = f.read()
        self.assertIn('"rendering"', snap); self.f.close()
        with open(self.f.path, "w") as f: f.write(snap)
        self.f = self.make().start(); time.sleep(.1); k = self.f.jobs[0]
        self.assertEqual(k["status"], "queued"); self.assertFalse(self.f.running); self.assertEqual(self.f.gpu["state"], "off")
        self.f.set_queue(True); self.done(k)

    def test_move(self):
        self.f.set_queue(False); a, b, c = self.add(), self.add(), self.add(); self.f.act(c["id"], "move", {"by": -1})
        self.assertEqual([x["id"] for x in self.f.jobs], [a["id"], c["id"], b["id"]])


class Settings(unittest.TestCase):
    def test_fps_keeps_length(self):
        s = {**SCENE, "frame_end": 1945}
        for fps, n in ((None, 1945), (24, 1945), (30, 2431), (60, 4862)):
            self.assertEqual(output_total(clean_settings({**SET, "frame_end": 1945, "fps": fps}, s), s), n)
    def test_spread(self): self.assertEqual(spread(1945), [1, 487, 973, 1459, 1945]); self.assertEqual(spread(2), [1, 2]); self.assertEqual(spread(1), [1])
    def test_bad(self):
        for bad in ({"engine": "BLENDER_WORKBENCH"}, {"gpu": "X"}, {"samples": 0}, {"samples": True}, {"samples": "64"}, {"height": 1081}, {"frame_start": 9, "frame_end": 2}, {"changes": 3}):
            with self.assertRaises(BadRequest, msg=bad): clean_settings({**SET, **bad}, SCENE)

    def test_changes(self):
        ok = {"cycles/max_bounces": 8, "view/exposure": 1, "cycles/use_denoising": False, "view/look": "High", "light/A/color": "#336699"}
        self.assertEqual(clean_changes(ok, CTL), ok)
        self.assertEqual(clean_changes({"cycles/max_bounces": 3, "view/look": "None"}, CTL), {})
        for i, v in (("cycles/max_bounces", 8.5), ("cycles/max_bounces", True), ("cycles/max_bounces", -1), ("cycles/max_bounces", float("nan")), ("view/exposure", 99), ("view/exposure", "1"), ("cycles/use_denoising", 1),
                     ("view/look", "Nope"), ("light/A/color", "red"), ("light/A/energy", 9.0), ("render/filepath", "/x"), ("view/look", ["High"])):
            with self.assertRaises(BadRequest, msg=(i, v)): clean_changes({i: v}, CTL)


class Steps(Base):
    def test_time_of_each_step_is_kept_for_next_time(self):
        now = time.time()
        self.f._learn({"0": now - 100, "1": now - 70, "3": now - 10})     # the upload was skipped
        self.assertEqual(self.f.usual, [30, 60, 30, 10])
        self.f.save()
        with open(self.f.path) as fh:
            self.assertEqual(json.load(fh)["usual"], [30, 60, 30, 10])


class Reuse(Base):
    def test_a_new_range_only_renders_the_new_frames(self):
        def add(a, z, **k):
            self.f.add_job({"file_id": "f1", "kind": "full", "settings": {**SET, "video": False, "fps": None, "frame_start": a, "frame_end": z, **k}})
            j = self.f.jobs[-1]; os.makedirs(self.f.out(j)); return j
        old = add(3, 6)
        for n in self.f.wanted(old):
            with open(self.f.frame(old, n), "w") as fh:
                fh.write(f"scene {n + 2}")
        new = add(5, 9); self.f._reuse(new)
        with open(self.f.frame(new, 1)) as fh:
            frame1 = fh.read()
        self.assertEqual((self.f.missing(new), new["reused"], frame1), ([3, 4, 5], 2, "scene 5"))
        other = add(3, 6, samples=8); self.f._reuse(other); self.assertEqual(len(self.f.missing(other)), 4)


class Http(Base):
    def setUp(self):
        super().setUp()
        def reader(p):
            with open(p, "rb") as f:
                if f.read(7) != b"BLENDER": raise ValueError("This is not a Blender file.")
            return {"scene": SCENE, "warnings": [], "controls": CTL}
        def previewer(blend, spec):
            self.previewed = spec; return "data:image/png;base64,AA=="
        def builder(blend, spec, out):
            self.built = spec
            for n in (spec["frame"], spec["frame"] + 1):
                with open(os.path.join(out, f"{n}.jpg"), "wb") as f: f.write(b"jpg")
            return subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        self.s = make_server(self.f, 0, reader, previewer, builder); threading.Thread(target=self.s.serve_forever, daemon=True).start()
    def tearDown(self): self.s.shutdown(); self.s.server_close(); super().tearDown()
    def call(self, m, p, body=None, **h):
        c = http.client.HTTPConnection("127.0.0.1", self.s.server_port, timeout=10)
        c.request(m, p, body if isinstance(body, bytes) else json.dumps(body) if body is not None else None, {k.replace("_", "-"): v for k, v in h.items()})
        r = c.getresponse(); b = r.read(); c.close(); return r, b

    def test_upload_render_and_download(self):
        r, b = self.call("POST", "/api/files?name=..%2F..%2FMy%20Scene.blend", b"BLENDER" + b"x" * 3_000_000); self.assertEqual(r.status, 200, b)
        f = json.loads(b); self.assertEqual(f["name"], "My Scene.blend")
        self.assertEqual(json.loads(self.call("GET", f"/api/files/{f['file_id']}")[1]), f); self.assertEqual(self.call("GET", "/api/files/abc")[0].status, 404)
        r, b = self.call("POST", "/api/jobs", {"file_id": f["file_id"], "name": "<b>x", "kind": "full", "settings": {**SET, "changes": {"cycles/max_bounces": 8}}}); self.assertEqual(r.status, 200, b)
        j = self.f.jobs[-1]; self.assertEqual(j["settings"]["changes"], {"cycles/max_bounces": 8}); self.done(j); v = json.loads(self.call("GET", "/api/state")[1])["jobs"][-1]
        self.assertEqual(self.call("GET", v["latest"])[1][:4], b"\x89PNG")
        r, b = self.call("GET", v["video"], Range="bytes=0-99"); self.assertEqual((r.status, len(b)), (206, 100))
        r, b = self.call("GET", v["video"], Range="bytes=999999999-"); self.assertEqual(r.status, 416)
    def test_preview_renders_one_workbench_frame_and_queues_nothing(self):
        body = {"file_id": "f1", "frame": 30, "settings": {**SET, "changes": {"cycles/max_bounces": 8}}}
        r, b = self.call("POST", "/api/preview", body); self.assertEqual((r.status, json.loads(b)), (200, {"image": "data:image/png;base64,AA=="}))
        got = self.previewed
        self.assertEqual((got["engine"], got["frame"], got["width"], got["height"], got["changes"]), ("WORKBENCH", 30, 1280, 720, {"cycles/max_bounces": 8}))
        self.assertEqual(self.f.jobs, [])
        self.assertNotIn("cycles/denoiser", got["changes"])
        for bad in ({"frame": -1}, {"frame": "1"}, {"file_id": "zz"}, {"file_id": []}, {"settings": {**SET, "changes": {"no/such": 1}}}):
            self.assertEqual(self.call("POST", "/api/preview", {**body, **bad})[0].status, 400, bad)
    def test_build_preview_serves_frames_and_cancels(self):
        self.assertEqual(json.loads(self.call("GET", "/api/build")[1]), {})
        r, b = self.call("POST", "/api/build", {"file_id": "f1", "settings": SET}); self.assertEqual(r.status, 200, b); s = json.loads(b)
        self.assertEqual((s["first"], s["done"], s["running"]), (self.built["frame"], 2, True))
        self.assertEqual((self.built["engine"], self.built["height"], self.built["last"]), ("WORKBENCH", 360, s["last"]))
        r, b = self.call("GET", f"/api/build/{s['id']}/{s['first']}.jpg"); self.assertEqual((b, r.getheader("Cache-Control")), (b"jpg", "max-age=86400"))
        s = json.loads(self.call("POST", "/api/build/cancel", {})[1]); self.assertEqual((s["running"], s["error"], s["done"]), (False, None, 2))
        self.built = None; same = {**SET, "frame_end": 2}                  # both frames are there: no Blender
        r = json.loads(self.call("POST", "/api/build", {"file_id": "f1", "settings": same})[1])
        self.assertEqual((r["id"], r["done"], r["running"], self.built), (s["id"], 2, False, None))
        self.assertEqual(self.call("POST", "/api/build", {"file_id": "zz", "settings": SET})[0].status, 400)
        s = json.loads(self.call("POST", "/api/build", {"file_id": "f1", "settings": {**SET, "frame_start": 3, "frame_end": 8}})[1])
        self.assertEqual((s["first"], s["last"]), (3, 8))
        self.assertEqual(self.f.jobs, [])
    def test_rejects(self):
        self.assertEqual(self.call("POST", "/api/files?name=a.blend", b"nope")[0].status, 400)
        self.assertEqual([x for x in os.listdir(os.path.join(self.dir.name, "files")) if x.endswith(".blend")], [])
        self.assertEqual(self.call("POST", "/api/files?name=a.txt", b"BLENDER")[0].status, 400)
        self.assertEqual(self.call("POST", "/api/jobs", b"{bad")[0].status, 400)
        self.assertEqual(self.call("POST", "/api/jobs/zz/cancel", {})[0].status, 404)
        self.assertEqual(self.call("POST", "/api/jobs/ab/cancel", {})[0].status, 400)
    def test_other_websites_are_blocked(self):
        self.assertEqual(self.call("POST", "/api/gpu/stop", {}, Origin="https://evil.example")[0].status, 403)
        self.assertEqual(self.call("GET", "/api/state", Host="evil.example")[0].status, 403)
        self.assertEqual(self.call("GET", "/..%2frun.py")[0].status, 404); self.assertEqual(self.call("GET", "/%2e%2e/farm/jobs.py")[0].status, 404)


if __name__ == "__main__": unittest.main()
