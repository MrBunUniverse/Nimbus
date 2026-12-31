#!/usr/bin/env python3
"""Fast maintenance check for Nimbus: local tools, unit tests, and optional online link/CLI checks (zero GPU cost)."""
import argparse, os, re, shutil, subprocess, sys, urllib.error, urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))


def run_cmd(cmd, timeout=15):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout + "\n" + p.stderr).strip()
    except (FileNotFoundError, subprocess.TimeoutExpired) as e:
        return 1, str(e)


def check_local_tools():
    ok = True
    py_ok = sys.version_info >= (3, 12)
    print(f"[{'OK' if py_ok else 'FAIL'}] Python {sys.version.split()[0]} (need >= 3.12)")
    ok &= py_ok

    colab = shutil.which("colab") or os.path.expanduser("~/.local/bin/colab")
    if os.path.isfile(colab):
        _, uv_out = run_cmd(["uv", "tool", "list"])
        ver = next((l.strip() for l in uv_out.splitlines() if "google-colab-cli" in l), "installed")
        print(f"[OK] colab: {ver} ({colab})")
    else:
        print("[WARN] colab not found (install: uv tool install google-colab-cli)")

    blender = "/Applications/Blender.app/Contents/MacOS/Blender"
    if os.path.isfile(blender):
        _, out = run_cmd([blender, "--version"])
        print(f"[OK] Blender: {(out.splitlines() or ['found'])[0]}")
    else:
        print(f"[WARN] Blender not found at {blender}")

    for name, flag in (("ffmpeg", "-version"), ("swiftc", "--version")):
        path = shutil.which(name)
        if path:
            _, out = run_cmd([path, flag])
            print(f"[OK] {name}: {(out.splitlines() or ['found'])[0]}")
        else:
            print(f"[WARN] {name} not found")
    return ok


def pinned_urls():
    urls = []
    with open(os.path.join(ROOT, "farm", "remote.py")) as f:
        m = re.search(r"https://download\.blender\.org/\S+\.tar\.xz", f.read())
        if m: urls.append(("Blender tarball", m.group(0)))
    with open(os.path.join(ROOT, "farm", "inbetween.py")) as f:
        m = re.search(r'URL\s*=\s*"(https://[^"]+)"', f.read())
        if m: urls.append(("Practical-RIFE weights", m.group(1)))
    return urls


def check_online():
    ok = True
    for label, url in pinned_urls():
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "nimbus-check/1"})
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                print(f"[OK] {label}: HTTP {r.status} ({url})")
        except urllib.error.HTTPError as e:
            print(f"[FAIL] {label}: HTTP {e.code} ({url})")
            ok = False
        except Exception as e:
            print(f"[FAIL] {label}: {e} ({url})")
            ok = False

    colab = shutil.which("colab") or os.path.expanduser("~/.local/bin/colab")
    if os.path.isfile(colab):
        rc, text = run_cmd([colab, "usage"], timeout=30)
        has_bal = bool(re.search(r"balance: ([\d.,]+)", text))
        if rc == 0 and has_bal:
            print("[OK] colab usage format matches farm/colab.py regex")
        else:
            print(f"[WARN] colab usage check did not match (rc={rc}); sign in or inspect farm/colab.py")
        rc, text = run_cmd([colab, "sessions"], timeout=30)
        has_sess = bool(re.search(r"^\[(.+?)\] (\S+) \| Hardware", text, re.M)) or "No active sessions" in text
        if rc == 0 and has_sess:
            print("[OK] colab sessions format matches farm/colab.py regex")
        else:
            print(f"[WARN] colab sessions check did not match (rc={rc}); sign in or inspect farm/colab.py")
    return ok


def run_tests():
    print("\nRunning unit tests...")
    p = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", os.path.join(ROOT, "tests")])
    return p.returncode == 0


def main():
    ap = argparse.ArgumentParser(description="Nimbus maintenance check")
    ap.add_argument("--online", action="store_true", help="Check pinned download URLs and Colab CLI output format (free, no GPU)")
    ap.add_argument("--skip-tests", action="store_true", help="Skip unittest suite")
    args = ap.parse_args()

    ok = check_local_tools()
    if args.online:
        ok &= check_online()
    if not args.skip_tests:
        ok &= run_tests()
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
