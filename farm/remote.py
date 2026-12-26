"""Runs on the Colab machine, inside its Python kernel. Starts Blender, hands over finished frames, and turns the machine off if the Mac goes quiet."""
import base64, io, json, os, shutil, signal, subprocess, sys, tarfile, threading, time

ROOT = "/content/farm"
OUT = os.path.join(ROOT, "out")
# after Blender, make the frames it skipped. A failure there is not the job's: the Mac has them rendered instead
THEN_BETWEEN = 'python=$0; script=$1; shift; "$@" || exit; "$python" "$script" || true'
BLENDER = "/content/blender/blender"
INSTALL = """set -e
cd /content
exec 9>blender-install.lock
flock 9
[ -x blender/blender ] && exit 0
apt-get -qq update && apt-get -qq install -y libxi6 libxxf86vm1 libxfixes3 libxrender1 libxkbcommon0 libsm6 libice6 libgl1 libegl1 > /dev/null
curl -fsSLO https://download.blender.org/release/Blender5.2/blender-5.2.6-linux-x64.tar.xz
echo "cb46b4a3f2cb033e4a1813d024ca5b184bd8738194e5aca8e6d313cd8a4cde4e  blender-5.2.6-linux-x64.tar.xz" | sha256sum -c
rm -rf blender.part && mkdir blender.part && tar xf blender-5.2.6-linux-x64.tar.xz -C blender.part --strip-components=1 && mv blender.part blender
rm blender-5.2.6-linux-x64.tar.xz
"""
# Colab supplies CUDA but usually only Mesa for EGL. Extract the exact matching
# graphics libraries once per VM without replacing the running kernel driver.
EEVEE = """set -e
cd /content/farm
if [ ! -d gl ]; then
    D=$(nvidia-smi --query-gpu=driver_version --format=csv,noheader | head -1)
    pkg=libnvidia-gl-${D%%.*}
    ver=$(apt-cache madison "$pkg" | awk -v d="$D-" 'index($3,d)==1 {print $3;exit}')
    [ -n "$ver" ] || { echo "Error: No matching NVIDIA graphics package for $D. Try Cycles."; exit 1; }
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    (cd "$tmp" && apt-get download "$pkg=$ver" && dpkg-deb -x ./*.deb gl)
    mv "$tmp/gl" gl
    rm -rf "$tmp"
fi
export LD_LIBRARY_PATH=$PWD/gl/usr/lib/x86_64-linux-gnu:$LD_LIBRARY_PATH
export __EGL_VENDOR_LIBRARY_FILENAMES=$PWD/gl/usr/share/glvnd/egl_vendor.d/10_nvidia.json
exec "$@"
"""
# Cycles only needs those libraries to composite on the GPU ($0 is the script above), so without them it renders as before.
CYCLES_GL = 'if bash -c "$0" nimbus true; then exec bash -c "$0" nimbus "$1" --gpu-backend opengl "${@:2}"; fi; exec "$@"'
process, deadline, watcher = None, None, None
gpu_samples, sampler = [], None


def _unassign():
    from google.colab import runtime
    runtime.unassign()


def _watch():
    while True:
        time.sleep(5)
        if time.monotonic() < deadline: continue
        stop()
        try: _unassign()
        except Exception as e: print("shutdown failed", e)
        time.sleep(30)


def beat(seconds):
    """The Mac is still there. Without another call within `seconds`, this machine turns itself off."""
    global deadline, watcher
    deadline = time.monotonic() + seconds
    if not watcher: watcher = threading.Thread(target=_watch, daemon=True); watcher.start()
    return {}


def install():
    p = subprocess.run(["bash", "-c", INSTALL], capture_output=True, text=True)
    return {"ok": p.returncode == 0, "error": (p.stderr.strip().splitlines() or [""])[-1][-200:]}


def stop():
    if process and process.poll() is None:
        try: os.killpg(process.pid, signal.SIGKILL)     # Blender may be a child of the shell that runs both steps
        except ProcessLookupError: pass
        process.wait()
    return {}


def start(spec):
    global process, io_sample, sampler
    if not sampler: sampler = threading.Thread(target=_sample_gpu, daemon=True); sampler.start()
    gpu_samples.clear()
    try:
        import psutil
        psutil.cpu_percent()  # baseline for the first reading
    except (ImportError, OSError, RuntimeError, AttributeError): pass
    stop(); keep = os.path.join(ROOT, "keep")
    subprocess.run(["rm", "-rf", OUT, keep]); os.makedirs(OUT)
    if spec.get("half"):
        os.makedirs(keep)
        if spec.get("anchors"):                             # rendered frames the Mac already has
            with tarfile.open(os.path.join(ROOT, "anchors.tar")) as t: t.extractall(keep, filter="data")
    with open(os.path.join(ROOT, "job.json"), "w") as f: json.dump(spec, f)
    # scripts inside the .blend stay off, like on the Mac
    cmd = [BLENDER, "-b", "--factory-startup", "--disable-autoexec"]
    if spec.get("engine") in ("EEVEE", "WORKBENCH"):
        cmd = ["bash", "-c", EEVEE, "nimbus", *cmd, "--gpu-backend", "opengl"]
    else:
        cmd = ["bash", "-c", CYCLES_GL, EEVEE, *cmd]
    cmd.extend([os.path.join(ROOT, spec["blend"]), "--python-exit-code", "1",
                "-P", os.path.join(ROOT, "blender_job.py"), "--", os.path.join(ROOT, "job.json"), OUT])
    if spec.get("half"): cmd = ["bash", "-c", THEN_BETWEEN, sys.executable, os.path.join(ROOT, "inbetween.py"), *cmd]
    with open(os.path.join(ROOT, "log.txt"), "w") as log:
        process = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    io_sample = (time.monotonic(), 0, 0)
    return {}


def _error():
    with open(os.path.join(ROOT, "log.txt"), errors="replace") as f: lines = [x.strip() for x in f.readlines()[-300:] if x.strip()]
    said = [x for x in lines if "Error" in x or "error" in x or "memory" in x]
    return (said or lines or ["no message"])[-1][-250:]


def disk_rates():
    """Blender storage I/O between samples, excluding reads served by cache."""
    global io_sample
    if not process or process.poll() is not None: return {}
    try:
        pid = process.pid
        try:                                    # a half job runs Blender from a shell
            with open(f"/proc/{pid}/task/{pid}/children") as f: pid = int(f.read().split()[0])
        except (OSError, ValueError, IndexError): pass
        with open(f"/proc/{pid}/io") as f:
            counters = dict(line.split() for line in f)
        now = time.monotonic()
        read, written = int(counters["read_bytes:"]), int(counters["write_bytes:"])
        before, old_read, old_written = io_sample
        io_sample = now, read, written
        elapsed = max(.001, now - before)
        return {"read_MBps": (read - old_read) / elapsed / 1e6, "write_MBps": (written - old_written) / elapsed / 1e6}
    except (OSError, ValueError, KeyError): return {}


def _gpu():
    line = subprocess.check_output(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total",
                                    "--format=csv,noheader,nounits"], text=True, timeout=1,
                                   stderr=subprocess.DEVNULL).splitlines()[0]
    return tuple(map(int, line.split(",")))


def _sample_gpu():
    """Frames are collected just as one finishes, when the GPU is idle. Read it all the way through instead."""
    while True:
        try: gpu_samples.append(_gpu()); del gpu_samples[:-60]
        except (OSError, subprocess.SubprocessError, ValueError, IndexError): pass
        time.sleep(1)


def metrics():
    """Best effort. A missing sensor must never block frame delivery."""
    result = disk_rates()
    try:
        import psutil
        mem = psutil.virtual_memory()
        result.update(cpu=psutil.cpu_percent(), ram_used=mem.total - mem.available, ram_total=mem.total)
    except (ImportError, OSError, RuntimeError, AttributeError): pass
    try:
        disk = shutil.disk_usage(ROOT)
        result.update(disk_used=disk.used, disk_total=disk.total)
    except OSError: pass
    try:
        seen = gpu_samples[:] or [_gpu()]
        gpu_samples.clear()
        util, used, total = zip(*seen)      # average load and peak memory since the last reading
        result.update(gpu=round(sum(util) / len(util)), vram_used=max(used) * 2**20, vram_total=total[-1] * 2**20)
    except (OSError, subprocess.SubprocessError, ValueError, IndexError): pass
    return result


def status(after):
    result = {}
    tmp = os.path.join(OUT, "tmp")
    try:
        with open(os.path.join(tmp, "progress.json")) as f: result["progress"] = json.load(f)
    except (OSError, ValueError): pass
    for level in (8, 1):
        path = os.path.join(tmp, f"draft-{level}.png")
        if level <= after or not os.path.isfile(path): continue
        try:
            from PIL import Image
            with Image.open(path) as image:
                image.thumbnail((640, 640))
                for quality in (80, 55, 30):
                    data = io.BytesIO()
                    image.convert("RGB").save(data, "JPEG", quality=quality)
                    if data.tell() <= 48_000:
                        result.update(draft=level, jpeg=base64.b64encode(data.getvalue()).decode())
                        return result
                    image.thumbnail((400, 400))
        except (ImportError, OSError, ValueError): pass
        # An unusable thumbnail should not wake every subsequent collect call.
        try: os.remove(path)
        except OSError: pass
    return result


def collect(saved, wait=4, most=30_000_000, after=0, inline=True):
    """Drop frames the Mac has saved, wait for new ones, and pack them into batch.tar."""
    for n in saved:
        try: os.remove(os.path.join(OUT, f"{n:05d}.png"))
        except FileNotFoundError: pass
    if not inline: after = 8
    end = time.monotonic() + wait
    while True:
        code = process.poll() if process else 1      # before listing, so a frame finished just now is not missed
        frames = sorted(int(x[:-4]) for x in os.listdir(OUT) if x.endswith(".png"))
        if frames or code is not None or time.monotonic() > end: break
        if any(level > after and os.path.isfile(os.path.join(OUT, "tmp", f"draft-{level}.png")) for level in (1, 8)): break
        time.sleep(.3)
    sample = metrics()
    live = status(after)
    try:
        with open(os.path.join(OUT, "tmp", "note.txt")) as f: live["note"] = f.read()
    except OSError: pass
    try:                                        # read after listing: a frame is listed before it appears
        with open(os.path.join(OUT, "tmp", "made.json")) as f: live["made"] = json.load(f)
    except (OSError, ValueError): pass
    if not frames:
        return {**live, "frames": [], "code": code, "error": _error() if code else "", "metrics": sample, "pending": 0}
    packed, size = [], 0
    with tarfile.open(os.path.join(ROOT, "batch.tar"), "w") as t:
        for n in frames:
            p = os.path.join(OUT, f"{n:05d}.png"); size += os.path.getsize(p)
            if len(packed) >= 512 or (packed and size > most): break
            t.add(p, f"{n:05d}.png"); packed.append(n)
    # Small batches fit in the kernel reply, avoiding a second CLI round trip.
    archive = os.path.join(ROOT, "batch.tar")
    if inline and os.path.getsize(archive) <= 192 * 1024:
        with open(archive, "rb") as f: live["archive"] = base64.b64encode(f.read()).decode()
    return {**live, "frames": packed, "code": code, "error": _error() if code else "",
            "metrics": sample, "pending": len(frames) - len(packed)}
