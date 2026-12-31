"""The real worker against a pretend Colab in this process: same remote.py, a fake Blender, no network and no units."""
import json, os, sys, tempfile, threading, time, unittest

import farm.jobs as jobs
import subprocess
from farm import remote
from farm.colab import Colab
from farm.worker import NoGpu, WorkerError, fake_png
from farm.jobs import Farm

BLENDER = """#!{python}
import json, os, sys, time
sys.path.insert(0, {root!r})
from farm.worker import fake_png
from farm.blender_job import anchor
job, out = sys.argv[-2:]; spec = json.load(open(job))
assert spec["step"] or not spec["half"]
frames = spec["frames"]
if spec["half"]:
    real = [n for n in frames if anchor(n, spec["total"], lambda m: None)]
    keep = os.path.join(os.path.dirname(out), "keep")
    os.makedirs(os.path.join(out, "tmp"), exist_ok=True)
    json.dump([n for n in frames if n not in real], open(os.path.join(out, "tmp", "pairs.json"), "w"))
    frames = real
for n in frames:
    time.sleep(.05)
    if spec["samples"] == 666: print("Error: System is out of GPU memory"); sys.exit(1)
    p = os.path.join(out, "frame.part"); open(p, "wb").write(fake_png(n, 9, 64, 36)); os.replace(p, os.path.join(out, f"{{n:05d}}.png"))
    if spec["half"]: os.link(os.path.join(out, f"{{n:05d}}.png"), os.path.join(keep, f"{{n:05d}}.png"))
"""
# stands in for inbetween.py (the real one needs torch): a frame is made only when both neighbours are in keep/
BETWEEN = """import json, os, shutil, time
root = os.path.dirname(os.path.abspath(__file__)); out, keep = os.path.join(root, "out"), os.path.join(root, "keep")
made = []
for n in json.load(open(os.path.join(out, "tmp", "pairs.json"))):
    a, b = (os.path.join(keep, f"{m:05d}.png") for m in (n - 1, n + 1))
    if n == REFUSE or not (os.path.exists(a) and os.path.exists(b)): continue
    made.append(n)
    mp = os.path.join(out, "tmp", "made.part")
    with open(mp, "w") as fh: json.dump(made, fh)
    os.replace(mp, os.path.join(out, "tmp", "made.json"))
    fp = os.path.join(out, "tmp", f"{n:05d}.part")
    shutil.copyfile(a, fp)
    os.replace(fp, os.path.join(out, f"{n:05d}.png"))
"""


class FakeColab(Colab):
    """Replaces only the command line."""
    def __init__(self, vm):
        super().__init__("colab", pause=.05); self.vm, self.sessions, self.calls = vm, {"other-gpu": "?"}, []
        self.full = self.offline = self.drop = self.refuse = 0; self.stuck = False; self.hook = lambda: None; self.units = 100.0; self.made = 0
        remote._unassign = lambda: self.sessions.pop(f"vm-{self.made}", None)

    def _run(self, cmd, *a, timeout=90, stop=None):
        self.calls.append((cmd, *a)); mine = f"vm-{self.made}"
        if self.offline: return 1, "no internet"
        if cmd == "sessions": return 0, "\n".join(f"[{n}] {e} | Hardware: L4 | Shape: Standard" for e, n in self.sessions.items()) or "[colab] No active sessions found on server."
        if cmd == "usage": return 0, f"Current balance: {self.units:.2f} compute units\nUsage rate: 2.73/hr\n"
        if cmd == "new":
            if self.full: self.full -= 1; return 1, "[colab] Backend returned HTTP 503 while allocating L4."
            self.hook(); self.made += 1; self.sessions[f"vm-{self.made}"] = "renderfarm"; return 0, "[colab] Session READY."
        if cmd == "stop":
            if self.stuck: return 1, "failed"
            if a[1] == "renderfarm": self.sessions.pop(mine, None); remote.stop()
            else: self.sessions.pop(a[1], None)
            return 0, ""
        if mine not in self.sessions: return 1, "appears to be lost (404/401)"
        if cmd == "upload":
            name = os.path.basename(a[3])
            with open(a[2], "rb") as f, open(os.path.join(self.vm, name), "wb") as g:
                g.write(BETWEEN.replace("REFUSE", str(self.refuse)).encode() if name == "inbetween.py" else f.read())
            return 0, ""
        if cmd == "download":
            with open(os.path.join(self.vm, "batch.tar"), "rb") as f, open(a[3], "wb") as g: g.write(f.read())
            return 0, ""
        with open(a[3]) as f: code = f.read()
        if "makedirs" in code: return 0, ""
        if "collect(" in code and self.drop: self.drop -= 1; return 1, "RuntimeError: Connection was lost."
        said = []; exec(code.replace("print(", "said("), {"said": said.append}); return 0, "\n".join(said)


class ColabJobs(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup); vm = os.path.join(t.name, "vm"); os.mkdir(vm)
        blender = os.path.join(t.name, "blender")
        with open(blender, "w") as f: f.write(BLENDER.format(python=sys.executable, root=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
        os.chmod(blender, 0o755)
        remote.ROOT, remote.OUT, remote.BLENDER, remote.INSTALL = vm, os.path.join(vm, "out"), blender, "true"
        sys.modules["remote"] = remote; jobs.RETRY, jobs.CHECK = .3, 0
        self.w = FakeColab(vm); self.f = Farm(os.path.join(t.name, "data"), self.w); self.addCleanup(self.f.close)
        self.f.set_prefs({"reserve_units": 5, "idle_minutes": 0})
        with open(self.f.blend("f1"), "wb") as g: g.write(b"BLENDER")
        self.f.add_file("f1", "x.blend", 7, {"scene": {"width": 64, "height": 36, "samples": 1, "fps": 24, "frame_start": 1, "frame_end": 20, "camera": True}, "warnings": [], "controls": []})

    def go(self, **s):
        self.f.add_job({"file_id": "f1", "kind": "full", "settings": {"gpu": "L4", "video": False, **s}}); self.f.start(); return self.f.jobs[-1]
    def until(self, ok, what="condition", t=20):
        end = time.time() + t
        while not ok():
            if time.time() > end: self.fail(f"timed out: {what} {self.f.gpu} {self.f.jobs}")
            time.sleep(.01)
    def off(self): self.until(lambda: self.f.gpu["state"] == "off" and list(self.w.sessions.values()) == ["?"], "GPU off, the other session kept")
    def count(self, cmd): return sum(c[0] == cmd for c in self.w.calls)

    def test_render_download_and_turn_off(self):
        self.w.sessions["vm-0"] = "renderfarm"          # a session left by a crash goes first
        j = self.go(); self.until(lambda: j["status"] == "done"); self.off()
        self.assertEqual(j["frames_done"], 20); self.assertEqual(self.f.missing(j), []); self.assertEqual(self.w.made, 1)
        self.assertAlmostEqual(j["sec_per_frame"], .055, delta=.03)       # the fake Blender needs .05 s, however frames arrive
        self.assertEqual(sorted(os.listdir(self.f.out(j))), [f"{n:05d}.png" for n in range(1, 21)])

    def test_half_job(self):
        j = self.go(half=True); self.until(lambda: j["status"] == "done"); self.off()
        self.assertEqual(sorted(j["generated"]), list(range(2, 20, 2))); self.assertNotIn("warning", j)
        self.assertEqual(sorted(os.listdir(self.f.out(j))), [f"{n:05d}.png" for n in range(1, 21)])

    def test_half_job_renders_what_could_not_be_made(self):
        self.w.refuse = 8
        j = self.go(half=True); self.until(lambda: j["status"] == "done"); self.off()
        self.assertEqual(sorted(j["generated"]), [2, 4, 6, 10, 12, 14, 16, 18]); self.assertEqual(self.f.missing(j), [])
        self.assertIn("1 in-between frame(s) were rendered instead", j["warning"])

    def test_resumed_half_job_sends_back_the_rendered_neighbours(self):
        self.f.add_job({"file_id": "f1", "kind": "full", "settings": {"gpu": "L4", "video": False, "half": True}}); j = self.f.jobs[-1]
        os.makedirs(self.f.out(j))
        for n in [*range(1, 20, 2), 20]:                    # every rendered frame arrived, then the session was lost
            with open(self.f.frame(j, n), "wb") as g: g.write(fake_png(n, 20, 64, 36))
        self.f.start(); self.until(lambda: j["status"] == "done"); self.off()
        self.assertEqual(sorted(j["generated"]), list(range(2, 20, 2))); self.assertNotIn("warning", j)

    def test_gpu_load_is_averaged_over_the_frame(self):
        remote.gpu_samples[:] = [(90, 2000, 15000), (100, 3000, 15000), (0, 1000, 15000)]
        got = remote.metrics()
        self.assertEqual((got["gpu"], got["vram_used"]), (63, 3000 * 2**20))

    def test_cycles_renders_with_or_without_graphics_libraries(self):
        say = lambda setup: subprocess.check_output(["bash", "-c", remote.CYCLES_GL, setup, "echo", "scene.blend"], text=True).strip()
        self.assertEqual(say('exec "$@"'), "--gpu-backend opengl scene.blend")
        self.assertEqual(say("exit 1"), "scene.blend")

    def test_inline_avoids_download_and_publishes_metrics(self):
        j = self.go(frame_end=6)
        self.until(lambda: j["frames_done"] > 0)
        self.assertTrue(self.w.performance["inline"])
        self.assertGreater(self.w.performance["resources"]["disk_total"], 0)
        self.until(lambda: j["status"] == "done")
        self.assertEqual(self.count("download"), 0)
        self.assertEqual(self.f.state()["performance"], {})
        self.off()

    def test_bad_inline_reply_uses_existing_tar(self):
        real = self.w._call
        def damage(*args, **kwargs):
            reply = real(*args, **kwargs)
            if "archive" in reply: reply["archive"] = "truncated!"
            return reply
        self.w._call = damage
        j = self.go(frame_end=3)
        self.until(lambda: j["status"] == "done")
        self.assertGreater(self.count("download"), 0)
        self.assertEqual(self.f.missing(j), [])
        self.off()

    def test_truncated_inline_output_retries_without_images(self):
        real = self.w._exec
        truncated = []
        def cut(code, *args):
            rc, text = real(code, *args)
            if '"archive"' in text and not truncated:
                truncated.append(True)
                return 0, text[:20]
            return rc, text
        self.w._exec = cut
        j = self.go(frame_end=2)
        self.until(lambda: j["status"] == "done")
        self.assertTrue(truncated)
        self.assertGreater(self.count("download"), 0)
        self.assertFalse(self.f.missing(j))
        self.off()

    def test_bad_draft_is_skipped(self):
        tmp = os.path.join(remote.OUT, "tmp")
        os.makedirs(tmp)
        draft = os.path.join(tmp, "draft-1.png")
        with open(draft, "wb") as f: f.write(b"bad")
        self.assertEqual(remote.status(0), {})
        self.assertFalse(os.path.exists(draft))

    def test_batch_limits_and_acknowledgement(self):
        for speed, limit in ((1, 30), (10, 60), (100, 96)):
            self.w.performance = {"download_MBps": speed}
            self.assertEqual(self.w._batch_limit(), limit * 1_000_000)
        os.makedirs(remote.OUT)
        for n in (1, 2, 3):
            with open(os.path.join(remote.OUT, f"{n:05d}.png"), "wb") as f: f.write(b"x" * 100_000)
        first = remote.collect([], most=200_000)
        self.assertEqual((first["frames"], first["pending"]), ([1, 2], 1))
        self.assertNotIn("archive", first)
        self.assertEqual(remote.collect([1], most=100_000)["frames"], [2])

    def test_disconnect_after_install_reuses_gpu(self):
        real = self.w._exec
        installs = []
        def disconnect(code, *args):
            result = real(code, *args)
            if "remote.install()" in code:
                installs.append(code)
                if len(installs) == 1: return 1, "The connection to Colab was lost."
            return result
        self.w._exec = disconnect
        j = self.go(frame_end=1)
        self.until(lambda: j["status"] == "done")
        self.assertEqual((len(installs), self.w.made), (2, 1))
        self.off()

    def test_dropped_connection_goes_on(self):
        self.w.drop = 3; j = self.go(); self.until(lambda: j["status"] == "done"); self.assertEqual(self.w.made, 1); self.off()

    def test_no_free_gpu_waits_and_tries_again(self):
        self.w.full = 2; j = self.go(); self.until(lambda: "no L4 free" in j["note"] and j["wait"]); self.assertEqual(self.f.gpu["state"], "off")
        with open(self.f.path) as f: self.assertTrue(json.load(f)["jobs"][0]["wait"])      # still known after a restart
        self.until(lambda: j["status"] == "done"); self.assertTrue(self.f.running); self.off()

    def test_lost_session_resumes_on_a_new_one(self):
        later = self.f._later; self.f._later = lambda j, s, note: later(j, .1, note)
        j = self.go(); self.until(lambda: j["frames_done"] >= 3); self.w.sessions.pop("vm-1")
        self.until(lambda: j["status"] == "done"); self.assertEqual(self.w.made, 2); self.off()

    def test_gpu_that_does_not_stop_is_shown_and_never_reused(self):
        j = self.go(frame_end=1); self.w.stuck = True; self.until(lambda: j["status"] == "done")
        self.until(lambda: "did not stop" in self.f.gpu["note"]); k = self.go2(); time.sleep(.5)
        self.assertEqual(k["frames_done"], 0); self.assertEqual(self.w.made, 1)
        self.w.stuck = False; self.f.set_queue(True); self.until(lambda: k["status"] == "done"); self.assertEqual(self.w.made, 2); self.off()
    def go2(self): self.f.add_job({"file_id": "f1", "kind": "test", "settings": {"gpu": "L4"}}); return self.f.jobs[-1]

    def test_unit_limit_stops_and_turns_off(self):
        j = self.go(); self.until(lambda: j["frames_done"] >= 2); self.w.units = 4.0; self.off(); self.assertEqual(j["status"], "queued"); self.assertFalse(self.f.running)

    def test_cancel_while_the_gpu_starts_turns_it_off(self):
        self.f.prefs["idle_minutes"] = 60; self.w.hook = lambda: self.f.act(self.f.jobs[0]["id"], "cancel", {})
        j = self.go(); self.until(lambda: j["status"] == "cancelled"); self.off(); self.assertEqual(self.w.made, 1)

    def test_stop_and_limit_end_an_idle_gpu(self):
        self.f.prefs["idle_minutes"] = 60; j = self.go(frame_end=1); self.until(lambda: j["status"] == "done" and self.f.gpu["state"] == "ready")
        self.w.units = 4.0; self.off()

    def test_failed_stop_ends_the_heartbeat(self):
        self.f.prefs["idle_minutes"] = 60; j = self.go(frame_end=1); self.until(lambda: j["status"] == "done"); self.w.stuck = True; self.f.stop_gpu()
        self.until(lambda: "did not stop" in self.f.gpu["note"]); self.assertFalse(self.w.is_open); self.w.stuck = False; self.f.stop_gpu(); self.off()

    def test_session_that_lost_its_name_is_replaced(self):
        later = self.f._later; self.f._later = lambda j, s, note: later(j, .1, note)
        j = self.go(); self.until(lambda: j["frames_done"] >= 2); real = self.w._run
        def run(cmd, *a, **k): return (1, "Session 'renderfarm' not found.") if self.w.sessions.get("vm-1") == "?" and cmd in ("exec", "download") else real(cmd, *a, **k)
        self.w._run = run; self.w.sessions["vm-1"] = "?"
        self.until(lambda: j["status"] == "done"); self.assertEqual(self.w.made, 2); self.off()

    def test_unrelated_cpu_during_gpu_shortage(self):
        for name, hardware, error in (("other", "CPU", NoGpu), ("renderfarm", "CPU", WorkerError),
                                      ("other", "L4", WorkerError), ("other", "unknown", WorkerError)):
            worker = Colab("colab")
            worker.clean = True
            replies = iter([(0, "No active sessions"), (1, "HTTP 503"),
                            (0, f"[{name}] vm | Hardware: {hardware} | Shape: Standard")])
            worker._run = lambda *a, **kw: next(replies)
            with self.assertRaises(error) as caught:
                worker.open("L4", 1, threading.Event())
            self.assertIs(type(caught.exception), error)

    def test_no_balance_no_spending(self):
        self.w.offline = 1; j = self.go(); self.until(lambda: "how many units" in j["note"]); self.assertEqual(self.w.made, 0)
        self.w.offline = 0; self.until(lambda: j["status"] == "done"); self.off()

    def test_cancel_while_making_the_video(self):
        self.f.ffmpeg = os.path.join(self.w.vm, "ffmpeg")
        with open(self.f.ffmpeg, "w") as g: g.write("#!/bin/sh\nexec sleep 30\n")
        os.chmod(self.f.ffmpeg, 0o755); j = self.go(video=True, frame_end=2); self.until(lambda: j["status"] == "finishing")
        self.f.act(j["id"], "cancel", {}); self.until(lambda: j["status"] == "cancelled", t=5); self.assertEqual(j["frames_done"], 2)

    def test_hung_or_stopped_command_is_ended(self):
        cli = os.path.join(self.w.vm, "cli")
        with open(cli, "w") as g: g.write("#!/bin/sh\necho 'RuntimeError: Connection was lost.'\nexec sleep 60\n")
        os.chmod(cli, 0o755); c = Colab(cli); t = time.time(); self.assertIn("lost", c._run("exec")[1]); self.assertLess(time.time() - t, 6)
        stop = threading.Event(); stop.set(); t = time.time(); self.assertEqual(c._run("upload", stop=stop)[0], 1); self.assertLess(time.time() - t, 2)

    def test_old_balance_still_counts_down(self):
        self.f.account["units"] = 6.0; self.f.gpu["type"] = "L4"; self.f.units_at = time.time() - 3600; self.assertEqual(self.f._blocked()[0], "units")
        self.f.units_at = time.time(); self.assertIsNone(self.f._blocked()[0])

    def test_blender_error_reaches_the_job(self):
        j = self.go(samples=666); self.until(lambda: j["status"] == "failed"); self.assertIn("out of GPU memory", j["error"]); self.off()

    def test_setup_failure_leaves_nothing_running(self):
        remote.INSTALL = "echo no disk >&2; exit 1"; j = self.go(); self.until(lambda: "no disk" in j["note"]); self.assertFalse(self.f.running)
        self.assertEqual(list(self.w.sessions.values()), ["?"]); self.assertEqual(self.f.gpu["state"], "error")

    def test_colab_turns_itself_off_when_the_mac_is_silent(self):
        self.w.made = 1; self.w.sessions["vm-1"] = "renderfarm"; remote.beat(0)
        self.until(lambda: "vm-1" not in self.w.sessions, "watcher"); remote.beat(600)


if __name__ == "__main__": unittest.main()
