"""Where frames come from. The Colab worker (colab.py) has the same methods as this simulator."""
import os, struct, time, zlib

from .blender_job import anchor


class WorkerError(Exception):
    """A plain sentence the user can act on."""


class NoGpu(WorkerError):
    """Colab is full. Waiting helps."""


class GpuLost(WorkerError):
    """The session is gone, the job is fine."""


def fake_png(n, total, w=960, h=540):
    t = n / max(total, 1); bar = int(w * t); rows = []
    for y in range(h):
        k = y / h; bg = bytes((int(38 + 60 * k), int(42 + 52 * k), int(52 + 48 * k)))
        rows.append(b"\0" + (bytes((236, 74, 126)) * bar + bg * (w - bar) if abs(y - h // 2) < 40 else bg * w))
    chunk = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(b"".join(rows), 1)) + chunk(b"IEND", b"")


class Simulator:
    mode = "simulated"

    def __init__(self, frame_seconds=None, start_seconds=None):
        self.frame_seconds = float(os.environ.get("FARM_SIM_FRAME", 0.4)) if frame_seconds is None else frame_seconds
        self.start_seconds = 3.0 if start_seconds is None else start_seconds
        self.units, self.rate, self.t = 781.8, 0.0, time.time()

    def say(self, step): pass            # the farm listens here
    def mark(self, job, n): pass         # frame n was made between two rendered ones
    def warn(self, job, text): pass

    def account(self):
        now = time.time(); self.units -= self.rate * (now - self.t) / 3600; self.t = now
        return {"connected": True, "units": round(self.units, 2), "rate": self.rate, "other_sessions": 0}

    def open(self, gpu, rate, stop):
        self.account(); self.rate = rate or 0.0
        stop.wait(self.start_seconds / 2); self.say(1); stop.wait(self.start_seconds / 2)

    def close(self):
        self.account(); self.rate = 0.0

    def render(self, job, blend, todo, out, stop):
        """Yield each frame number once its complete PNG is in `out`. May yield None while waiting."""
        self.say(3)
        half, total = job["kind"] == "full" and job["settings"].get("half"), job["output_total"]
        made = [n for n in todo if half and not anchor(n, total, lambda m: None)]
        for n in [n for n in todo if n not in made] + made:
            if stop.wait(self.frame_seconds / (10 if n in made else 1)): return
            if n in made: self.mark(job, n)
            part = os.path.join(out, f"{n:05d}.part")
            with open(part, "wb") as f: f.write(fake_png(n, job["output_total"]))
            os.replace(part, os.path.join(out, f"{n:05d}.png"))
            yield n
