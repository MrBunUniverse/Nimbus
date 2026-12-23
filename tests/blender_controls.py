"""Inside Blender, no rendering: change every control, read it back.
/Applications/Blender.app/Contents/MacOS/Blender -b --factory-startup --disable-autoexec FILE.blend --python-exit-code 1 -P tests/blender_controls.py"""
import os, sys
import bpy
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "farm"))
import controls
s = bpy.context.scene; before = controls.describe(s)
flat = lambda g: {i["id"]: i for x in g for y in x["sections"] for i in y["items"]}
f = flat(before); all_ids = {i.partition("?")[0] for g in controls.CATALOG if isinstance(g[2], list) for x in g[2] for i in x[1]}
print("MISSING", sorted(all_ids - set(f)))
print("COUNT", len(f), {g["id"]: sum(len(x["items"]) for x in g["sections"]) for g in before})
want = {}
for i, d in f.items():
    v = d["value"]
    if d["type"] == "bool": n = not v
    elif d["type"] == "enum": n = next((o["value"] for o in d["options"] if o["value"] != v), v)
    elif d["type"] == "color": n = "#336699"
    else:
        lo = d["min"] if d["min"] is not None else -1e6; hi = d["max"] if d["max"] is not None else 1e6
        n = v + 1 if v + 1 <= hi else v - 1 if v - 1 >= lo else (lo + hi) / 2
    if i.endswith("aperture_blades"): n = 5
    if i != "cycles/denoiser": want[i] = n
bad = []
for i, n in want.items():       # one at a time: some settings change what others allow
    controls.apply(s, {i: n})
    if i == "scene/camera": got = s.camera.name
    elif i == "world/strength": got = controls._background(s).default_value
    else: got = controls._item(s, i)["value"]
    ok = abs(got - n) < 1e-3 * max(1, abs(n)) if isinstance(n, float) else got == n
    if not ok: bad.append((i, n, got))
    controls.apply(s, {i: f[i]["value"]})
print("BAD", bad); print("NEEDS", [i for i, d in f.items() if d.get("needs") and d["needs"]["id"] not in f])
assert not bad
