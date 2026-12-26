"""The real GPU: drives one Google Colab session through Google's `colab` command. Only ever stops the session it made."""
import base64, io, json, os, re, shutil, subprocess, tarfile, tempfile, time

from .worker import GpuLost, NoGpu, WorkerError

NAME = "renderfarm"
HERE = os.path.dirname(os.path.abspath(__file__))
QUIET = 600         # Colab turns itself off after this many seconds without a word from the Mac
OFFLINE = 480       # give up on a silent connection a little before that
PNG = (b"\x89PNG\r\n\x1a\n", b"IEND\xaeB`\x82")


class IncompleteReply(WorkerError):
    """Kernel output was truncated."""


class Colab:
    mode = "colab"

    def __init__(self, cli=None, name=NAME, pause=5):
        self.performance = {}
        self.cli = cli or shutil.which("colab") or os.path.expanduser("~/.local/bin/colab")
        self.name, self.pause = name, pause
        self.clean = False          # a session left by a crash has been dealt with
        self.endpoint = None        # Colab's own id for our session
        self.is_open, self.beaten, self.uploaded = False, 0, set()

    def say(self, step): pass           # the farm listens here
    def mark(self, job, n): pass        # the farm listens here: frame n was made between two rendered ones
    def warn(self, job, text): pass

    # ---------- the command line ----------
    def _run(self, *a, timeout=90, stop=None):
        """Exit code and output. `stop` ends the command early; never pass it for `new`, which must not be cut in half."""
        with tempfile.TemporaryFile("w+", errors="replace") as said:
            try: p = subprocess.Popen([self.cli, *a], stdin=subprocess.DEVNULL, stdout=said, stderr=subprocess.STDOUT, start_new_session=True)
            except FileNotFoundError: raise WorkerError("Google's colab command is not installed on this Mac.")
            def text(): said.seek(0); return said.read()
            end = time.monotonic() + timeout; look = time.monotonic() + 3; why = None
            while why is None:
                try: return p.wait(.2), text()
                except subprocess.TimeoutExpired: pass
                now = time.monotonic()
                if stop and stop.is_set(): why = "Stopped."
                elif now > end: why = "Colab took too long to answer."
                elif now > look:            # the command can print this and then hang
                    look = now + 3
                    if a[0] == "exec" and "Connection was lost." in text(): why = "The connection to Colab was lost."
            p.kill(); p.wait(); return 1, why

    def _sessions(self, *, skip_cpu=False):
        """{endpoint: name} of everything running on the account. Raises when Colab cannot be asked."""
        code, text = self._run("sessions")
        found = {m[2]: m[1] for m in re.finditer(r"^\[(.+?)\] (\S+) \| Hardware", text, re.M)}
        if code or not (found or "No active sessions" in text): raise WorkerError("Colab did not answer.")
        if skip_cpu:
            for match in re.finditer(r"^\[.+?\] (\S+) \| Hardware: CPU(?: \||$)", text, re.M):
                if found.get(match[1]) != self.name:
                    found.pop(match[1], None)
        return found

    def _ours(self, sessions): return [e for e, n in sessions.items() if n == self.name or e == self.endpoint]

    def _exec(self, code, idle=90, stop=None):
        with tempfile.NamedTemporaryFile("w", suffix=".py") as f:
            f.write(code); f.flush()
            return self._run("exec", "-s", self.name, "-f", f.name, "--timeout", str(idle), timeout=idle + 60, stop=stop)

    def _call(self, code, idle=90, stop=None):
        """Run a function of remote.py in the session and return its answer."""
        rc, text = self._exec(f"import sys, json\nif '/content/farm' not in sys.path: sys.path.insert(0, '/content/farm')\nimport remote\nremote.beat({max(QUIET, idle)})\nprint('FARM ' + json.dumps(remote.{code}))\n", idle, stop)
        for line in text.splitlines():
            if line.startswith("FARM ") and not rc:
                try: result = json.loads(line[5:])
                except ValueError as e: raise IncompleteReply("Colab sent an incomplete reply.") from e
                self.beaten = time.time()
                return result
        raise WorkerError(f"Colab did not run a command: {(text.strip().splitlines() or ['no answer'])[-1][-200:]}")

    def _upload(self, path, name, stop):
        rc, text = self._run("upload", "-s", self.name, path, f"/content/{name}", timeout=3600, stop=stop)
        if rc: raise WorkerError(f"The upload to Colab failed: {text.strip()[-200:]}")
        self.beaten = time.time()

    # ---------- what the farm uses ----------
    def account(self):
        if not self.clean: self.close()             # left running by a crash
        if self.is_open and time.time() - self.beaten > 120:
            try: self._call("beat(600)")
            except WorkerError: pass                # the next job finds out
        code, text = self._run("usage")
        units = re.search(r"balance: ([\d.,]+)", text); rate = re.search(r"rate: ([\d.,]+)", text)
        if code or not units: raise WorkerError("Colab did not say how many units are left.")
        s = self._sessions()
        return {"connected": True, "units": float(units[1].replace(",", "")), "rate": float(rate[1].replace(",", "")) if rate else 0, "other_sessions": len(s) - len(self._ours(s))}

    def open(self, gpu, rate, stop):
        if not self.clean: self.close()
        before = self._sessions()
        code, text = self._run("new", "-s", self.name, "--gpu", gpu, timeout=600)
        if code or "READY" not in text:
            if set(self._sessions(skip_cpu=True)) - set(before): raise WorkerError("Colab may have started a GPU this page cannot see. Check Manage sessions in Colab.")
            if re.search(r"HTTP 50\d", text): raise NoGpu(f"Colab has no {gpu} free right now.")
            if "Allocation refused" in text: raise WorkerError("Colab refused the GPU: too many sessions are open, or your account reached a temporary limit.")
            if "rejected accelerator" in text: raise WorkerError(f"Your Colab account cannot use {gpu}.")
            raise WorkerError(f"Colab did not start a GPU: {(text.strip().splitlines() or ['no answer'])[-1][-200:]}")
        self.is_open, self.uploaded = True, set()
        self.endpoint = next(iter(self._ours(self._sessions())), None)
        if stop.is_set(): return
        self.say(1); self._exec("import os; os.makedirs('/content/farm', exist_ok=True)")
        for f in ("remote.py", "blender_job.py", "controls.py", "inbetween.py"): self._upload(os.path.join(HERE, f), "farm/" + f, stop)
        self._call("beat(600)")                     # from here on Colab can turn itself off
        if stop.is_set(): return
        try: done = self._call("install()", idle=900, stop=stop)
        except WorkerError as e:
            # A dropped CLI connection can leave the installer running in the kernel.
            if "connection to colab was lost" not in str(e).lower() or stop.wait(self.pause): raise
            done = self._call("install()", idle=900, stop=stop)
        if not done["ok"]: raise WorkerError(f"Blender could not be installed on Colab: {done['error']}")

    def close(self):
        """Returns only when Colab confirms that our session is gone."""
        self.is_open = False                        # from now on let Colab's own shutdown run out, in case ours fails
        for e in self._ours(self._sessions()):
            code, _ = self._run("stop", "-s", self.name)
            if code: self._run("stop", "-s", e)
        for _ in range(4):
            if not self._ours(self._sessions()): break
            time.sleep(self.pause)
        else: raise WorkerError("Colab still lists it as running.")
        self.clean, self.endpoint, self.uploaded = True, None, set()

    def _batch_limit(self):
        # Target about six seconds of transfer when a backlog develops.
        speed = self.performance.get("download_MBps")
        if not speed: return 30_000_000
        return int(max(30, min(96, speed * 6))) * 1_000_000

    def render(self, job, blend, todo, out, stop):
        """Yield each frame number once its complete PNG is in `out`, and None while waiting."""
        self.performance = {}
        # The CLI retains exec output locally. Bound image data in its history.
        inline_budget = 4 * 1024**2
        seen = time.time(); saved = []; left = set(todo); name = os.path.basename(blend); s = job["settings"]; started = False
        half = job["kind"] == "full" and s.get("half"); made = set()
        while left:
            if stop.is_set():
                try: self._call("stop()")
                except WorkerError: pass            # the watcher on Colab still turns it off
                return
            try:
                if name not in self.uploaded:
                    self.say(2); self._call("beat(3600)")
                    begin = time.monotonic()
                    self._upload(blend, "farm/" + name, stop)
                    self.performance = {"upload_MBps": os.path.getsize(blend) / 1e6 / max(.001, time.monotonic() - begin)}
                    self.uploaded.add(name)
                if not started:
                    self.say(3)
                    anchors = self._send_anchors(left, out, job.get("generated", []), stop) if half else False
                    spec = {"half": bool(half), "step": bool(job["kind"] == "full" and s.get("half")), "total": job["output_total"], "anchors": anchors, "preview": s.get("preview", False) and not job.get("frames_done"), "engine": s.get("engine", "CYCLES"), "blend": name, "frames": sorted(left), "width": job["width"], "height": s["height"] and job["height"], **{k: s[k] for k in ("samples", "fps", "frame_start", "frame_end", "changes")}}
                    self._call(f"start(json.loads({json.dumps(spec)!r}))", stop=stop); started = True
                inline = inline_budget >= 256 * 1024
                after = self.performance.get("draft", 0)
                try:
                    got = self._call(f"collect({saved!r}, most={self._batch_limit()}, after={after}, inline={inline})", idle=40, stop=stop)
                except IncompleteReply:
                    if not inline or stop.is_set(): raise
                    # Some kernels truncate large outputs. Unacknowledged frames remain on Colab.
                    inline_budget = 0
                    yield None
                    continue
                inline_budget -= len(got.get("archive", ""))
                self.performance = {**self.performance, **{k: got[k] for k in ("draft", "jpeg", "progress") if k in got},
                                    "resources": got.get("metrics", {}), "sampled": time.time(),
                                    "pending": got.get("pending", 0), "receiving": len(got["frames"])}
                saved = []
                made.update(got.get("made", []))
                if got.get("note"): self.warn(job, got["note"])
                if got["frames"]:
                    try:
                        saved = self._fetch(got["frames"], left, out, stop, got.get("archive"), mark=lambda n: n in made and self.mark(job, n))
                    except (WorkerError, ValueError):
                        if not got.get("archive"): raise
                        inline_budget = 0
                        saved = self._fetch(got["frames"], left, out, stop, mark=lambda n: n in made and self.mark(job, n))
                    finally: self.performance = {**self.performance, "receiving": 0}
                seen = time.time()
            except WorkerError as e:
                if stop.is_set(): continue
                try: gone = self.name not in self._sessions().values()      # without its name the command cannot reach it, even if it still runs
                except WorkerError: gone = False
                if gone or time.time() - max(seen, self.beaten) > OFFLINE: raise GpuLost("Colab closed the session." if gone else f"The connection to Colab was lost. {e}")
                yield None
                stop.wait(self.pause); continue
            for n in saved: left.discard(n); yield n
            if not got["frames"]:
                if got["code"] is not None:
                    if got["code"]: raise WorkerError(f"Blender stopped: {got['error']}")
                    if not half: return
                    # whatever was not made between two frames is rendered like any other
                    try: why = self._call("_error()")
                    except WorkerError: why = ""
                    self.warn(job, f"{len(left)} in-between frame(s) were rendered instead. {why.removeprefix('Error: ')}")
                    half = started = False; continue
                yield None

    def _send_anchors(self, left, out, generated, stop):
        """A resumed job: Colab needs the rendered neighbours it will not render again."""
        near = {m for n in left for m in (n - 1, n + 1)} - left - set(generated)
        paths = [p for p in (os.path.join(out, f"{m:05d}.png") for m in sorted(near)) if os.path.isfile(p)]
        if not paths: return False
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            tar = os.path.join(tmp, "anchors.tar")
            with tarfile.open(tar, "w") as t:
                for p in paths: t.add(p, os.path.basename(p))
            self._call("beat(3600)")            # a big upload must not outlast the watchdog
            self._upload(tar, "farm/anchors.tar", stop)
        return True

    def _fetch(self, frames, left, out, stop, archive=None, mark=lambda n: None):
        """Download batch.tar and keep only whole pictures this job asked for."""
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            path = os.path.join(tmp, "batch.tar")
            if archive:
                source = io.BytesIO(base64.b64decode(archive, validate=True))
            else:
                begin = time.monotonic()
                rc, text = self._run("download", "-s", self.name, "/content/farm/batch.tar", path, timeout=600, stop=stop)
                if rc: raise WorkerError(f"The download from Colab failed: {text.strip()[-200:]}")
                source = None
                speed = os.path.getsize(path) / 1e6 / max(.001, time.monotonic() - begin)
                self.performance = {**self.performance, "download_MBps": speed}
            good = []
            try:
                with tarfile.open(path, fileobj=source) as t:
                    for n in frames:
                        info = t.getmember(f"{n:05d}.png"); data = t.extractfile(info).read()
                        if n not in left or not (data.startswith(PNG[0]) and data.endswith(PNG[1])): continue
                        part = os.path.join(tmp, "part")
                        with open(part, "wb") as f: f.write(data)
                        os.utime(part, (info.mtime, info.mtime))
                        mark(n)             # recorded before the file is there
                        os.replace(part, os.path.join(out, f"{n:05d}.png")); good.append(n)
            except (tarfile.TarError, KeyError, EOFError) as e: raise WorkerError(f"A download from Colab was damaged: {e}")
        if not good: raise WorkerError("A download from Colab had no whole frames.")
        self.performance = {**self.performance, "inline": bool(archive), "batch": len(good)}
        return good
