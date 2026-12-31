"""Job queue: one GPU, one job at a time. Frames on disk are the truth, so any job can resume."""
import json, math, os, re, secrets, shutil, subprocess, threading, time

from .worker import GpuLost, NoGpu, WorkerError

GPUS = [{"id": "T4", "rate": 1.32, "blurb": "Quick tests"}, {"id": "L4", "rate": 2.73, "blurb": "Recommended"}, {"id": "G4", "rate": None, "blurb": "Heavy scenes"}]
RATE = {g["id"]: g["rate"] for g in GPUS}
ACTIVE = ("preparing", "rendering", "finishing")
MIN_DISK_GB = 2
RETRY = 300                 # seconds between tries when Colab has no free GPU
UNKNOWN = "Waiting for Colab to say how many units are left."
CHECK = 60                  # seconds between looks at the unit balance


class BadRequest(Exception): pass


def _int(v, lo, hi, what, none=False):
    if v is None and none: return None
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise BadRequest(f"{what} must be a whole number from {lo} to {hi}.")
    return v


def items(controls): return {i["id"]: i for g in controls for x in g["sections"] for i in x["items"]}


def clean_changes(changes, controls):
    """Only ids this file really has, with the right type and range. Values equal to the saved ones are dropped."""
    if changes is None: return {}
    if not isinstance(changes, dict): raise BadRequest("Changed settings are not valid.")
    known, out = items(controls), {}
    for i, v in changes.items():
        d = known.get(i)
        if not d: raise BadRequest(f"This file has no setting {i[:80]}.")
        t = d["type"]; number = isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
        ok = {"bool": isinstance(v, bool), "int": number and v == int(v), "float": number, "color": isinstance(v, str) and bool(re.fullmatch("#[0-9a-f]{6}", v)),
              "enum": isinstance(v, str) and any(v == o["value"] for o in d.get("options", []))}[t]
        if not ok: raise BadRequest(f"{d['label']} has a value that does not fit.")
        if number and (d["min"] is not None and v < d["min"] or d["max"] is not None and v > d["max"]): raise BadRequest(f"{d['label']} must be from {d['min']} to {d['max']}." if d["max"] is not None else f"{d['label']} must be at least {d['min']}.")
        if d["animated"]: raise BadRequest(f"{d['label']} is animated in Blender, so it cannot be changed here.")
        if t == "int": v = int(v)
        if v != d["value"]: out[i] = v
    return out


def clean_settings(s, scene, controls=()):
    if not isinstance(s, dict): raise BadRequest("Settings are missing.")
    if s.get("gpu") not in RATE: raise BadRequest("Choose a GPU from the list.")
    a = _int(s.get("frame_start", scene["frame_start"]), 0, 1_000_000, "First frame")
    z = _int(s.get("frame_end", scene["frame_end"]), 0, 1_000_000, "Last frame")
    if z < a: raise BadRequest("Last frame must be after the first frame.")
    h = _int(s.get("height"), 64, 4320, "Height", True)
    if h and h % 2: raise BadRequest("Height must be an even number.")
    engine = s.get("engine", "CYCLES")
    if engine not in ("CYCLES", "EEVEE", "WORKBENCH"): raise BadRequest("Choose Cycles, EEVEE or Workbench.")
    return {"engine": engine, "preview": s.get("preview") is True, "gpu": s["gpu"], "height": h, "samples": _int(s.get("samples"), 1, 65536, "Samples", True),
            "fps": _int(s.get("fps"), 1, 240, "FPS", True), "frame_start": a, "frame_end": z,
            "changes": clean_changes(s.get("changes"), controls), "video": s.get("video") is not False, "half": s.get("half") is True}


def differences(s, scene, controls):
    """[what, before, after] for every setting that differs from the file, for people to read."""
    best = next(g["id"] for g in GPUS if g["blurb"] == "Recommended")
    out = [["GPU", best, s["gpu"]]] if s["gpu"] != best else []
    engine = s.get("engine", "CYCLES")
    if engine != scene.get("engine", "CYCLES"): out.append(["Engine", scene.get("engine", "CYCLES"), engine])
    if engine == "EEVEE": scene = {**scene, "samples": scene.get("eevee_samples", "As saved")}
    if s["height"]: out.append(["Resolution", f"{scene['height']}p", f"{s['height']}p"])
    out += [[label, scene[k], s[k]] for k, label in (("samples", "Samples"), ("fps", "FPS"), ("frame_start", "First frame"), ("frame_end", "Last frame")) if s[k] is not None and s[k] != scene[k]]
    if s.get("preview"): out.append(["Early preview", "Off", "On"])
    if not s["video"]: out.append(["Make video", "On", "Off"])
    if s.get("half"): out.append(["Render half, interpolate", "Off", "On"])
    def say(d, v):
        if d["type"] == "bool": return "On" if v else "Off"
        if d["type"] == "enum": return next((o.get("label", v) for o in d["options"] if o["value"] == v), v)
        return f"{v} {d['unit']}" if d.get("unit") else v
    for g in controls:
        for x in g["sections"]:
            for d in x["items"]:
                if d["id"] in s["changes"]: out.append([d["label"] if x["label"] in ("", d["label"]) else f"{x['label']}: {d['label']}", say(d, d["value"]), say(d, s["changes"][d["id"]])])
    return out


def output_total(s, scene):
    """Other fps keeps the video length, so the number of frames changes."""
    return max(1, round((s["frame_end"] - s["frame_start"] + 1) * (s["fps"] or scene["fps"]) / scene["fps"]))


def rendered(s, total):
    """About how many of a full job's frames Blender renders."""
    return total // 2 + 1 if s.get("half") else total


def test_frames(total):
    return sorted({1 + round((total - 1) * i / 4) for i in range(5)})


class Farm:
    def __init__(self, data, worker, ffmpeg="ffmpeg"):
        self.data, self.worker, self.ffmpeg = os.path.abspath(data), worker, ffmpeg
        # started from an app, PATH has no Homebrew
        self.ffmpeg = shutil.which(ffmpeg) or shutil.which(ffmpeg, path="/opt/homebrew/bin:/usr/local/bin") or ffmpeg
        for d in ("files", "output"): os.makedirs(os.path.join(self.data, d), exist_ok=True)
        self.path = os.path.join(self.data, "state.json")
        self.cv = threading.Condition(threading.RLock())
        self.stop = threading.Event()       # interrupts the active job
        self.why = None                     # "cancel" | "gpu" | "units" | "disk"
        self.quit = False
        self.close_now = False              # Stop GPU was pressed
        self.gpu = {"state": "off", "type": None, "since": None, "note": ""}
        self.idle_since = None
        self.removed = {}                   # job id -> (place, job), for Undo
        self.worker.say, self.worker.mark, self.worker.warn = self._say, self._mark, self._warn
        self.retry_at = 0                   # no new GPU before this time
        self.checked = 0; self.units_at = time.time()
        self.account = {"connected": False, "units": None, "rate": 0, "other_sessions": 0}
        s = {}
        if os.path.exists(self.path):
            with open(self.path) as f: s = json.load(f)
        self.files, self.jobs = s.get("files", {}), s.get("jobs", [])
        self.prefs = {"reserve_units": 5, "idle_minutes": 5, **s.get("prefs", {})}
        self.running = s.get("queue_running", True)
        self.usual = s.get("usual") or [40, 90, 30, 20]     # seconds per step of getting ready: guesses until one has run
        for j in self.jobs:
            j["settings"].setdefault("engine", "CYCLES")
            j["settings"].setdefault("preview", False)
            j["settings"].setdefault("half", False)
            if j["status"] in ACTIVE:       # the app closed mid-job: never start paid work again by itself
                j.update(status="queued", note="Interrupted. Resume the queue to continue."); self.running = False
        self.thread = threading.Thread(target=self._loop, daemon=True)

    def start(self): self.thread.start(); return self

    def close(self):
        with self.cv: self.quit = True; self._interrupt("gpu"); self.cv.notify_all()
        if self.thread.ident: self.thread.join(900)               # a request for a GPU may be under way: wait, then turn it off

    # ---------- reading ----------
    def save(self):
        part = self.path + ".part"
        with open(part, "w") as f:
            json.dump({"files": self.files, "jobs": self.jobs, "prefs": self.prefs, "queue_running": self.running, "usual": self.usual}, f, indent=1)
        os.replace(part, self.path)

    def out(self, j): return os.path.join(self.data, "output", j["folder"])
    def frame(self, j, n): return os.path.join(self.out(j), f"{n:05d}.png")
    def wanted(self, j): return j["frame_numbers"] or range(1, j["frames_total"] + 1)
    def missing(self, j):
        have = set(os.listdir(self.out(j))) if os.path.isdir(self.out(j)) else set()
        return [n for n in self.wanted(j) if f"{n:05d}.png" not in have]
    def _reuse(self, j):
        """Copy the frames an earlier job of this file already rendered with the same picture settings."""
        if j["kind"] == "test": return      # a test is there to time the render
        look = lambda x: (x["file_id"], x["width"], x["height"], x["base_fps"], {k: v for k, v in x["settings"].items() if k not in ("gpu", "video", "preview", "half", "frame_start", "frame_end")})
        a, z, fps = j["settings"]["frame_start"], j["settings"]["frame_end"], j["settings"]["fps"]
        step = j["base_fps"] / fps if fps else 1        # scene frames between two output frames
        with self.cv: others = [k for k in self.jobs if k is not j and look(k) == look(j)]
        need = self.missing(j); got = []
        for n in need:
            t = a + (n - 1) * step
            if t > z + 1e-6: continue
            for k in others:
                m = (t - k["settings"]["frame_start"]) / step + 1
                if abs(m - round(m)) > 1e-6 or m < 1 or t > k["settings"]["frame_end"] + 1e-6 or not os.path.isfile(self.frame(k, round(m))): continue
                if round(m) in k.get("generated", ()): continue      # never pass an in-between off as a render
                part = self.frame(j, n) + ".part"
                shutil.copyfile(self.frame(k, round(m)), part); os.replace(part, self.frame(j, n))
                got.append(n); break
        if got:
            with self.cv: j.update(reused=j.get("reused", 0) + len(got), last=j["last"] or got[-1]); self.save()

    def disk_gb(self): return shutil.disk_usage(self.data).free / 1e9

    def job(self, jid):
        for j in self.jobs:
            if j["id"] == jid: return j
        raise BadRequest("That job no longer exists.")

    def state(self):
        with self.cv:
            jobs = []
            for j in self.jobs:
                v = {k: x for k, x in j.items() if k not in ("folder", "last", "base_fps", "resumed")}
                v["generated"] = len(j.get("generated", ()))
                v["output_dir"] = self.out(j)
                v["latest"] = f"/api/jobs/{j['id']}/frames/{j['last']}.png" if j["last"] else None
                v["video"] = f"/api/jobs/{j['id']}/video" if j["video"] else None
                left = j["frames_total"] - j["frames_done"]
                if j["kind"] == "full" and j["settings"]["half"]: left = max(0, rendered(j["settings"], j["frames_total"]) - (j["frames_done"] - v["generated"]))
                spf = j["sec_per_frame"]; rate = RATE[j["settings"]["gpu"]]
                v["eta_s"] = round(left * spf) if spf and j["status"] in ("rendering", "queued") else None
                v["units_left_est"] = round(v["eta_s"] * rate / 3600, 2) if v["eta_s"] is not None and rate else None
                v["units_used"] = round(j["units_used"], 2)
                jobs.append(v)
            perf = getattr(self.worker, "performance", {}) if self.gpu["state"] == "busy" else {}
            return {"performance": perf, "mode": self.worker.mode, "account": self.account, "gpu": dict(self.gpu), "prefs": self.prefs, "gpus": GPUS, "usual": list(self.usual),
                    "disk_free_gb": round(self.disk_gb(), 1), "queue_running": self.running, "jobs": json.loads(json.dumps(jobs))}

    # ---------- actions ----------
    def add_file(self, fid, name, size, info):
        with self.cv:
            f = {"file_id": fid, "name": name, "size": size, "scene": info["scene"], "warnings": info["warnings"]}
            with open(self._controls(fid), "w") as h: json.dump(info["controls"], h)    # large, so not in state.json
            self.files[fid] = f; self.save()
            return self.file(fid)

    def _controls(self, fid): return os.path.join(self.data, "files", fid + ".json")

    def file(self, fid):
        with self.cv:
            if fid not in self.files: raise BadRequest("Add the Blender file again.")
            with open(self._controls(fid)) as h: controls = json.load(h)
            # Nimbus's default, whatever the file says (see use_gpu). Set on read, so older uploads show it too.
            if d := items(controls).get("cycles/denoising_use_gpu"): d["value"] = True
            return {**self.files[fid], "controls": controls}

    def blend(self, fid): return os.path.join(self.data, "files", fid + ".blend")

    def preview_spec(self, d):
        """What a preview of one frame renders: the sidebar's settings, in Workbench, at most 720p."""
        with self.cv:
            fid = d.get("file_id")
            if not isinstance(fid, str) or fid not in self.files: raise BadRequest("Add the Blender file again.")
            f = self.file(fid); scene = f["scene"]
            if not scene["camera"]: raise BadRequest("This scene has no active camera.")
            s = clean_settings(d.get("settings"), scene, f["controls"])
            s["changes"].pop("cycles/denoiser", None)       # OptiX is for the Colab GPU: this Mac's Blender refuses it
            h = min(s["height"] or scene["height"], 720) // 2 * 2
            return {**s, "engine": "WORKBENCH", "samples": None, "fps": None, "height": h,
                    "width": round(h * scene["width"] / scene["height"] / 2) * 2, "frame": _int(d.get("frame"), 0, 1_000_000, "Frame")}

    def build_spec(self, d):
        """A preview of In to Out, at most 360p."""
        with self.cv:
            spec = self.preview_spec({**d, "frame": 0}); scene = self.files[d["file_id"]]["scene"]
            first, last = spec["frame_start"], spec["frame_end"]
            if last - first >= 10_000: raise BadRequest("A preview can be up to 10,000 frames. Shorten the range.")
            h = min(spec["height"], 360)
            return {**spec, "frame": first, "last": last, "height": h, "width": round(h * scene["width"] / scene["height"] / 2) * 2}

    def add_job(self, d):
        with self.cv:
            f = self.files.get(d.get("file_id")) if isinstance(d.get("file_id"), str) else None
            if not f: raise BadRequest("Add the Blender file again.")
            if d.get("kind") not in ("test", "full", "frame"): raise BadRequest("Choose a test, a single frame or the full render.")
            if not f["scene"]["camera"]: raise BadRequest("This scene has no active camera.")
            name = self._name(d.get("name") or f["name"].removesuffix(".blend")); jid = secrets.token_hex(4)
            self.jobs.append({
                "id": jid, "name": name, "file": f["name"], "file_id": f["file_id"], "kind": d["kind"], "status": "queued", "note": "", "wait": False, "step": 0,
                **self._plan(f, d["kind"], d.get("settings"), d.get("frame")), "frames_done": 0, "sec_per_frame": None, "units_used": 0.0, "seconds": 0,
                "video": None, "estimate": None, "created": time.time(), "started": None, "finished": None, "error": None, "last": None,
                "folder": self._folder(name, d["kind"])})
            self._changed()

    def _name(self, v): return str(v).strip()[:80] or "Untitled"
    def _folder(self, name, kind): return f"{re.sub(r'[^A-Za-z0-9]+', '-', name).strip('-')[:40] or 'render'}-{kind}-{secrets.token_hex(4)}"

    def _plan(self, f, kind, settings, frame=None):
        """Everything about a job that follows from its settings."""
        scene, controls = f["scene"], self.file(f["file_id"])["controls"]
        s = clean_settings(settings, scene, controls); total = output_total(s, scene)
        if total > 99_999: raise BadRequest("That is more than 99,999 frames. Choose a shorter range or lower FPS.")
        nums = test_frames(total) if kind == "test" else None
        if kind == "frame":     # asked for as Blender numbers it; files are numbered from 1 and follow the FPS
            frame = _int(frame, s["frame_start"], s["frame_end"], "Frame")
            nums = [min(total, round((frame - s["frame_start"]) * (s["fps"] or scene["fps"]) / scene["fps"]) + 1)]
        h = s["height"] or scene["height"]
        return {"settings": s, "diff": differences(s, scene, controls), "width": round(h * scene["width"] / scene["height"] / 2) * 2 if s["height"] else scene["width"], "height": h,
                "frames_total": len(nums) if nums else total, "frame_numbers": nums, "frame": frame if kind == "frame" else None, "output_total": total, "base_fps": scene["fps"]}

    def act(self, jid, action, d):
        with self.cv:
            if action == "restore":
                if jid not in self.removed: raise BadRequest("That job cannot be brought back.")
                place, j = self.removed.pop(jid); self.jobs.insert(place, j); return self._changed()
            j = self.job(jid); st = j["status"]
            if action == "cancel":
                if st in ACTIVE: j["note"] = "Stopping"; self._interrupt("cancel")
                elif st == "queued": j.update(status="cancelled", note="", finished=time.time())
                else: raise BadRequest("This job is not running.")
            elif action == "retry":
                if st not in ("failed", "cancelled"): raise BadRequest("Only a failed or cancelled job can be retried.")
                j.update(status="queued", error=None, note="", finished=None); j.pop("warning", None)
                self.jobs.remove(j); self.jobs.append(j)
            elif action == "full":
                if j["kind"] != "test" or st != "done": raise BadRequest("Finish the test first.")
                self.add_job({"file_id": j["file_id"], "name": d.get("name") or j["name"], "kind": "full", "settings": j["settings"]})
                new = self.jobs[-1]
                if j["estimate"]: new["sec_per_frame"] = j["sec_per_frame"]
            elif action == "move":
                by = d.get("by")
                if by not in (-1, 1) or isinstance(by, bool) or st != "queued": raise BadRequest("Only waiting jobs can be moved.")
                q = [i for i, x in enumerate(self.jobs) if x["status"] == "queued"]; a = q.index(self.jobs.index(j)); b = a + by
                if 0 <= b < len(q): self.jobs[q[a]], self.jobs[q[b]] = self.jobs[q[b]], self.jobs[q[a]]
            elif action == "remove":
                if st in ACTIVE: raise BadRequest("Cancel this job before removing it.")
                self.removed[jid] = (self.jobs.index(j), j); self.jobs.remove(j)
            elif action == "rename": j["name"] = self._name(d.get("name") or j["name"])
            elif action == "update":
                if st != "queued": raise BadRequest("This job has already started, so it cannot be changed.")
                f = self.files.get(j["file_id"])
                if not f: raise BadRequest("Add the Blender file again.")
                new = self._plan(f, j["kind"], d.get("settings"), j.get("frame")); look = lambda s: {k: v for k, v in s.items() if k not in ("gpu", "video", "preview", "half")}
                if look(new["settings"]) != look(j["settings"]):      # never mix frames with different settings in one folder
                    j.update(frames_done=0, last=None, folder=self._folder(j["name"], j["kind"])); j.pop("generated", None)
                if look(new["settings"]) != look(j["settings"]) or new["settings"]["gpu"] != j["settings"]["gpu"]: j.update(sec_per_frame=None)
                if not new["settings"]["half"] and j.get("generated"):      # keep the renders, drop only what was made between them
                    for n in j.pop("generated"):
                        if os.path.isfile(self.frame(j, n)): os.remove(self.frame(j, n))
                    j.update(frames_done=0, last=None)
                j.update(new, note="", wait=False); self.retry_at = 0
            elif action == "reveal":
                if not os.path.isdir(self.out(j)): raise BadRequest("This job has no files yet.")
                subprocess.run(["open", self.out(j)], check=False)
            else: raise BadRequest("Unknown action.")
            self._changed()

    def set_queue(self, running):
        if not isinstance(running, bool): raise BadRequest("Queue must be on or off.")
        with self.cv:
            self.running = running; self.retry_at = 0
            if running:
                for j in self.jobs:
                    if j["status"] == "queued": j.update(note="", wait=False)
            if running and self.gpu["state"] == "error": self.gpu.update(state="off", note="")
            self._changed()

    def stop_gpu(self):
        with self.cv:
            self.running = False; self.close_now = True; self._interrupt("gpu"); self._changed()

    def set_prefs(self, d):
        with self.cv:
            self.prefs = {"reserve_units": _int(d.get("reserve_units"), 0, 100_000, "Units to keep"),
                          "idle_minutes": _int(d.get("idle_minutes"), 0, 60, "Idle minutes")}
            self._changed()

    def _changed(self): self.save(); self.cv.notify_all()
    def _interrupt(self, why):
        if why == "cancel" or not self.stop.is_set(): self.why = why; self.stop.set()

    # ---------- the runner thread ----------
    def _set_gpu(self, state, note="", **k):
        with self.cv: self.gpu.update(state=state, note=note, **k)

    def _close_gpu(self):
        if self.gpu["state"] in ("off", "error"): return
        self._set_gpu("stopping")
        try: self.worker.close(); self._set_gpu("off", type=None, since=None); self.checked = 0
        except Exception as e:              # money may still be running: say so and keep trying
            self._set_gpu("ready", f"The GPU did not stop: {e} Check Manage sessions in Colab.")
            self.idle_since = time.time() - self.prefs["idle_minutes"] * 60 + 15
        else: self.idle_since = None

    def _blocked(self):
        u = self.account.get("units")
        if u is not None and self.worker.mode != "simulated" and self.gpu["type"]:      # what was used since the last answer from Colab
            u = round(u - (RATE[self.gpu["type"]] or self.account.get("rate") or 0) * (time.time() - self.units_at) / 3600, 2)
        if u is not None and u <= self.prefs["reserve_units"]: return "units", f"Paused. You have {u} units left and chose to keep {self.prefs['reserve_units']}."
        if self.disk_gb() < MIN_DISK_GB: return "disk", "Paused. This Mac is almost out of disk space."
        return None, ""

    def _check_account(self):
        if time.time() - self.checked < CHECK and self.worker.mode != "simulated": return
        self.checked = time.time()
        try: self.account = self.worker.account(); self.units_at = self.checked
        except Exception as e: self.account = {**self.account, "connected": False, "error": str(e)}

    def _mark(self, j, n):
        """Saved before the file appears, so a restart cannot take an in-between for a render."""
        with self.cv:
            if n not in j.setdefault("generated", []): j["generated"].append(n); self.save()

    def _warn(self, j, text):
        with self.cv: j["warning"] = text.strip()[:300]; self.save()

    def _say(self, step):
        """The worker reached a step of getting ready: 0 GPU, 1 Blender, 2 upload, 3 scene."""
        with self.cv:
            for j in self.jobs:
                if j["status"] == "preparing": j["step"] = step; j["marks"][str(step)] = time.time()

    def _learn(self, marks):
        """The first frame arrived, so every step that ran has its time. A skipped step keeps its old one."""
        at = sorted((int(k), t) for k, t in marks.items())
        for (i, a), (_, b) in zip(at, at[1:] + [(None, time.time())]):
            if b - a >= 1: self.usual[i] = round(b - a)

    def _later(self, j, seconds, note, wait=False):
        """Keep the job first in line and try again by itself."""
        with self.cv:
            self._end(j, "queued"); self.retry_at = time.time() + seconds
            j.update(wait=wait, note=f"{note} Trying again at {time.strftime('%H:%M', time.localtime(self.retry_at))}."); self._changed()

    def _pause(self, j, note):
        self._end(j, "queued")
        with self.cv: self.running = False; j["note"] = note; self._changed()

    def _loop(self):
        while True:
            with self.cv:
                if self.quit: break
                closing, self.close_now = self.close_now, False
            if closing: self._close_gpu(); continue
            self._check_account()
            with self.cv:
                if self.quit: break
                if self.close_now: continue
                j = next((x for x in self.jobs if x["status"] == "queued"), None) if self.running and time.time() >= self.retry_at else None
                if j and self.account.get("units") is None and self.missing(j):      # never spend without knowing the balance
                    if j["note"] != UNKNOWN: j["note"] = UNKNOWN; self.save()
                    j = None
                if j:
                    self.stop.clear(); self.why = None
                    why, note = self._blocked() if self.missing(j) else (None, "")   # only the video left: no GPU needed
                    if why: self.running = False; j["note"] = note; self.save(); j = None
                    else: j.update(status="preparing", note="Starting", wait=False, step=0, marks={"0": time.time()}, error=None, started=j["started"] or time.time(), resumed=time.time()); self.save()
            if j:
                before = j["frames_done"]
                try: self._run(j)
                except GpuLost as e:
                    self._close_gpu()       # also makes sure that nothing keeps running
                    if self._stopped(j): pass
                    elif j["frames_done"] > before: self._later(j, 30, str(e))
                    else: self._pause(j, str(e))
                except Exception as e: self._end(j, "failed", str(e) if isinstance(e, WorkerError) else f"Something went wrong: {e}")
                if not self.gpu["note"]: self.idle_since = time.time()      # else keep the quick retry of a GPU that did not stop
                self.checked = 0
                continue
            idle = self.idle_since is not None and time.time() - self.idle_since >= self.prefs["idle_minutes"] * 60
            if self.gpu["state"] == "ready" and (idle or (self._blocked()[0] == "units" and not self.gpu["note"])): self._close_gpu(); continue
            with self.cv: self.cv.wait(1)
        self._close_gpu()

    def _end(self, j, status, error=None):
        with self.cv:
            j["seconds"] = round(j.get("seconds", 0) + time.time() - j["resumed"], 1)    # working time only, not time spent waiting
            j.update(status=status, note="", error=error, finished=None if status == "queued" else time.time())
            if self.gpu["state"] == "busy": self.gpu["state"] = "ready"
            self._changed()

    def _stopped(self, j):
        """True if something asked this job to stop; puts it in the right place."""
        if not self.stop.is_set(): return False
        if self.why == "cancel": self._end(j, "cancelled"); return True
        self._end(j, "queued")
        with self.cv:
            self.running = False
            j["note"] = self._blocked()[1] or "Paused because the GPU was stopped."; self._changed()
        if self.why in ("units", "disk"): self._close_gpu()
        return True

    def _run(self, j):
        want = j["settings"]["gpu"]; os.makedirs(self.out(j), exist_ok=True)
        self._reuse(j)
        todo = self.missing(j)
        with self.cv: j["frames_done"] = j["frames_total"] - len(todo); self.save()
        if todo:
            if self.gpu["state"] == "ready" and (self.gpu["type"] != want or self.gpu["note"]):
                self._close_gpu()
                if self.gpu["state"] != "off": return self._later(j, 60, "The last GPU did not stop yet.")
            if self.gpu["state"] in ("off", "error"):
                self._set_gpu("starting", type=want, since=time.time())
                try: self.worker.open(want, RATE[want], self.stop)
                except Exception as e:      # not this job's fault: keep it waiting
                    said = str(e) if isinstance(e, WorkerError) else f"Something went wrong: {e}"
                    self._set_gpu("ready"); self._close_gpu()       # it may have started before it failed
                    if self._stopped(j): return
                    if self.gpu["state"] == "off" and not isinstance(e, NoGpu): self._set_gpu("error", said)
                    if not isinstance(e, NoGpu): return self._pause(j, said)
                    return self._later(j, RETRY, said, wait=True)
                self._set_gpu("ready")
                if self.stop.is_set(): self._close_gpu()       # setup was cut short: this GPU cannot be used again
            if self._stopped(j): return
            self._set_gpu("busy")
            with self.cv: j.update(note="Loading the scene")
            t = tick = time.time(); times = []; first = True
            for n in self.worker.render(j, self.blend(j["file_id"]), todo, self.out(j), self.stop):
                if n is None: self._watch_limits(); continue
                now = time.time(); made = os.path.getmtime(self.frame(j, n))      # frames can arrive together, so use when each was rendered
                between = n in j.get("generated", ())       # far quicker, so it says nothing about rendering
                if not between:
                    if not first: times = (times + [max(0, made - t)])[-30:]   # the first frame also loads the scene
                    first = False; t = made
                with self.cv:
                    if j["status"] == "preparing": self._learn(j["marks"])
                    if times: j["sec_per_frame"] = round(sum(times) / len(times), 2)
                    j["units_used"] += (RATE[want] or 0) * (now - tick) / 3600; tick = now
                    j.update(status="rendering", frames_done=j["frames_done"] + 1, last=n, note=f"{'Making in-between' if between else 'Rendering'} frame {n}")
                    self.save()
                self._watch_limits()
            with self.cv: j["units_used"] += (RATE[want] or 0) * (time.time() - tick) / 3600
            left = self.missing(j)
            if (left or self.why == "cancel") and self._stopped(j): return
            if left: raise WorkerError(f"{len(left)} frame(s) did not arrive. Retry renders only those.")
        with self.cv: j.update(status="finishing", note="Making the video" if j["kind"] == "full" and j["settings"]["video"] else "Finishing"); self.save()
        if self.gpu["state"] == "busy": self._set_gpu("ready")
        if j["kind"] == "test":
            spf = j["sec_per_frame"]; rate = RATE[want]
            if spf:
                seconds = spf * rendered(j["settings"], j["output_total"])
                j["estimate"] = {"seconds": round(seconds), "units": round(seconds * rate / 3600, 1) if rate else None}
        elif j["kind"] == "full" and j["settings"]["video"]:
            self._video(j)
            if not j["video"] and self._stopped(j): return
        self._end(j, "done")

    def _watch_limits(self):
        self._check_account()
        why, _ = self._blocked()
        if why: self._interrupt(why)

    def _video(self, j):
        part = os.path.join(self.out(j), "video.part.mp4"); fps = j["settings"]["fps"] or j["base_fps"]
        try:
            p = subprocess.Popen([self.ffmpeg, "-v", "error", "-y", "-framerate", str(fps), "-start_number", "1", "-i", os.path.join(self.out(j), "%05d.png"),
                                "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", "-movflags", "+faststart", part], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        except FileNotFoundError: raise WorkerError("All frames are done, but ffmpeg is not installed, so there is no video.")
        while True:
            try: _, said = p.communicate(timeout=.3); break
            except subprocess.TimeoutExpired:
                if self.quit or (self.stop.is_set() and self.why == "cancel"): p.kill(); p.communicate(); os.remove(part) if os.path.exists(part) else None; return
        if p.returncode: raise WorkerError(f"All frames are done, but the video failed: {said.strip()[-200:]}")
        os.replace(part, os.path.join(self.out(j), "video.mp4")); j["video"] = True
