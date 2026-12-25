"""Runs on the Colab machine, inside its Python kernel. Starts Blender, hands over finished frames, and turns the machine off if the Mac goes quiet."""
import json, os, subprocess, tarfile, threading, time

ROOT = "/content/farm"
OUT = os.path.join(ROOT, "out")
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
process, deadline, watcher = None, None, None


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
    if process and process.poll() is None: process.kill(); process.wait()
    return {}


def start(spec):
    global process
    stop(); subprocess.run(["rm", "-rf", OUT]); os.makedirs(OUT)
    with open(os.path.join(ROOT, "job.json"), "w") as f: json.dump(spec, f)
    # scripts inside the .blend stay off, like on the Mac
    cmd = [BLENDER, "-b", "--factory-startup", "--disable-autoexec"]
    if spec.get("engine") == "EEVEE":
        cmd = ["bash", "-c", EEVEE, "nimbus", *cmd, "--gpu-backend", "opengl"]
    cmd.extend([os.path.join(ROOT, spec["blend"]), "--python-exit-code", "1",
                "-P", os.path.join(ROOT, "blender_job.py"), "--", os.path.join(ROOT, "job.json"), OUT])
    with open(os.path.join(ROOT, "log.txt"), "w") as log:
        process = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT)
    return {}


def _error():
    with open(os.path.join(ROOT, "log.txt"), errors="replace") as f: lines = [x.strip() for x in f.readlines()[-300:] if x.strip()]
    said = [x for x in lines if "Error" in x or "error" in x or "memory" in x]
    return (said or lines or ["no message"])[-1][-250:]


def collect(saved, wait=10, most=30e6):
    """Drop frames the Mac has saved, wait for new ones, and pack them into batch.tar."""
    for n in saved:
        try: os.remove(os.path.join(OUT, f"{n:05d}.png"))
        except FileNotFoundError: pass
    end = time.monotonic() + wait
    while True:
        code = process.poll() if process else 1      # before listing, so a frame finished just now is not missed
        frames = sorted(int(x[:-4]) for x in os.listdir(OUT) if x.endswith(".png"))
        if frames or code is not None or time.monotonic() > end: break
        time.sleep(.3)
    packed, size = [], 0
    with tarfile.open(os.path.join(ROOT, "batch.tar"), "w") as t:
        for n in frames:
            p = os.path.join(OUT, f"{n:05d}.png"); size += os.path.getsize(p)
            if packed and size > most: break
            t.add(p, f"{n:05d}.png"); packed.append(n)
    return {"frames": packed, "code": code, "error": _error() if code else ""}
