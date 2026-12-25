"""Every render setting the sidebar offers. Runs inside Blender: `describe` reads a file's controls, `apply` sets changes.

Names, limits, choices and help text come from Blender itself. This file only chooses, groups and orders them.
An id is "root/property" or "root/name/property", e.g. "cycles/max_bounces" or "light/Key_Softbox/energy".
"""
import math

# (group id, label, [(section label, [ids; "id?other=value" is only useful when `other` has that value])])
CATALOG = [
    ("workbench", "Workbench", [
        ("Workbench", ["workbench/render_aa", "shading/light", "shading/color_type", "shading/show_shadows", "shading/show_cavity"])]),
    ("sampling", "Sampling", [
        ("Noise", ["cycles/use_adaptive_sampling", "cycles/adaptive_threshold?cycles/use_adaptive_sampling=1", "cycles/adaptive_min_samples?cycles/use_adaptive_sampling=1", "cycles/time_limit"]),
        ("Denoise", ["cycles/use_denoising", "cycles/denoiser?cycles/use_denoising=1", "cycles/denoising_input_passes?cycles/use_denoising=1", "cycles/denoising_prefilter?cycles/denoiser=OPENIMAGEDENOISE", "cycles/denoising_quality?cycles/denoiser=OPENIMAGEDENOISE", "cycles/denoising_use_gpu?cycles/denoiser=OPENIMAGEDENOISE"]),
        ("Lights", ["cycles/use_light_tree", "cycles/light_sampling_threshold", "cycles/direct_light_sampling_type"]),
        ("Pattern", ["cycles/seed", "cycles/use_animated_seed", "cycles/sampling_pattern", "cycles/auto_scrambling_distance", "cycles/scrambling_distance", "cycles/min_light_bounces", "cycles/min_transparent_bounces", "cycles/use_layer_samples"])]),
    ("light-paths", "Light paths", [
        ("Bounces", ["cycles/max_bounces", "cycles/diffuse_bounces", "cycles/glossy_bounces", "cycles/transmission_bounces", "cycles/volume_bounces", "cycles/transparent_max_bounces"]),
        ("Clamping", ["cycles/sample_clamp_direct", "cycles/sample_clamp_indirect"]),
        ("Caustics", ["cycles/caustics_reflective", "cycles/caustics_refractive", "cycles/blur_glossy"]),
        ("Fast global illumination", ["cycles/use_fast_gi", "cycles/fast_gi_method?cycles/use_fast_gi=1", "cycles/ao_bounces_render?cycles/use_fast_gi=1"])]),
    ("color", "Color", [
        ("View", ["display/display_device", "view/view_transform", "view/look", "view/exposure", "view/gamma"]),
        ("White balance", ["view/use_white_balance", "view/white_balance_temperature?view/use_white_balance=1", "view/white_balance_tint?view/use_white_balance=1"]),
        ("Curves and dither", ["view/use_curve_mapping", "render/dither_intensity"])]),
    ("film", "Film", [
        ("Film", ["cycles/film_exposure", "render/film_transparent", "cycles/film_transparent_glass?render/film_transparent=1", "cycles/film_transparent_roughness?cycles/film_transparent_glass=1"]),
        ("Pixel filter", ["cycles/pixel_filter_type", "cycles/filter_width"])]),
    ("motion", "Motion blur", [
        ("Motion blur", ["render/use_motion_blur", "render/motion_blur_shutter?render/use_motion_blur=1", "render/motion_blur_position?render/use_motion_blur=1", "cycles/rolling_shutter_type?render/use_motion_blur=1", "cycles/rolling_shutter_duration?cycles/rolling_shutter_type=TOP"])]),
    ("camera", "Camera", "cameras"),
    ("lights", "Lights", "lights"),
    ("visible", "Visible objects", "collections"),
    ("geometry", "Geometry", [
        ("Simplify", ["render/use_simplify", "render/simplify_subdivision_render?render/use_simplify=1", "render/simplify_child_particles_render?render/use_simplify=1", "render/simplify_volumes?render/use_simplify=1", "render/use_simplify_normals?render/use_simplify=1"]),
        ("Culling", ["cycles/use_camera_cull?render/use_simplify=1", "cycles/camera_cull_margin?cycles/use_camera_cull=1", "cycles/use_distance_cull?render/use_simplify=1", "cycles/distance_cull_margin?cycles/use_distance_cull=1"]),
        ("Subdivision", ["cycles/dicing_rate", "cycles/offscreen_dicing_scale", "cycles/max_subdivisions"]),
        ("Hair", ["curves/shape", "curves/subdivisions?curves/shape=RIBBONS"]),
        ("Volumes", ["cycles/volume_biased", "cycles/volume_step_rate?cycles/volume_biased=1", "cycles/volume_max_steps?cycles/volume_biased=1"])]),
    ("speed", "Speed and memory", [
        ("Memory", ["render/use_persistent_data", "cycles/use_auto_tile", "cycles/tile_size?cycles/use_auto_tile=1", "cycles/texture_limit_render", "cycles/texture_resolution_render", "render/use_texture_cache"]),
        ("Acceleration", ["cycles/debug_use_spatial_splits", "cycles/debug_use_hair_bvh", "cycles/debug_use_compact_bvh"])]),
    ("output", "Output", [
        ("Picture file", ["image/color_mode", "image/color_depth", "image/compression"]),
        ("Pixel shape", ["render/pixel_aspect_x", "render/pixel_aspect_y"]),
        ("Render region", ["render/use_border", "render/use_crop_to_border?render/use_border=1", "render/border_min_x?render/use_border=1", "render/border_max_x?render/use_border=1", "render/border_min_y?render/use_border=1", "render/border_max_y?render/use_border=1"]),
        ("After render", ["render/use_compositing", "render/use_sequencer", "render/compositor_device?render/use_compositing=1", "render/compositor_precision?render/use_compositing=1"]),
        ("Text on picture", ["render/use_stamp"] + [f"render/{p}?render/use_stamp=1" for p in ("stamp_font_size", "use_stamp_labels", "use_stamp_frame", "use_stamp_time", "use_stamp_date", "use_stamp_render_time", "use_stamp_camera", "use_stamp_lens", "use_stamp_scene", "use_stamp_filename", "use_stamp_memory", "use_stamp_hostname")])]),
]
LABEL = {"workbench/render_aa": "Anti-aliasing", "shading/color_type": "Color from", "shading/show_shadows": "Shadows", "shading/show_cavity": "Cavity", "cycles/use_adaptive_sampling": "Stop early when clean", "cycles/adaptive_threshold": "Noise threshold", "cycles/adaptive_min_samples": "Minimum samples", "cycles/time_limit": "Time limit per frame",
         "cycles/use_denoising": "Denoise", "cycles/denoising_use_gpu": "Denoise on GPU", "cycles/max_bounces": "Total", "cycles/diffuse_bounces": "Diffuse", "cycles/glossy_bounces": "Glossy", "cycles/transmission_bounces": "Transmission",
         "cycles/volume_bounces": "Volume", "cycles/transparent_max_bounces": "Transparent", "cycles/sample_clamp_direct": "Direct light", "cycles/sample_clamp_indirect": "Indirect light", "cycles/caustics_reflective": "Reflective",
         "cycles/caustics_refractive": "Refractive", "cycles/use_fast_gi": "Use fast GI", "cycles/film_exposure": "Film exposure", "view/exposure": "Exposure", "view/use_white_balance": "Use white balance", "view/use_curve_mapping": "Use saved curves",
         "render/film_transparent": "Transparent background", "render/use_motion_blur": "Motion blur", "render/use_simplify": "Simplify", "render/use_border": "Render only a region", "render/use_crop_to_border": "Crop to region",
         "render/use_stamp": "Show text on picture", "cycles/use_camera_cull": "Hide what the camera cannot see", "cycles/use_distance_cull": "Hide what is far away", "image/color_mode": "Channels", "image/color_depth": "Bits per channel",
         "render/use_persistent_data": "Keep scene in memory", "cycles/use_animated_seed": "New noise each frame", "cycles/texture_limit_render": "Texture size limit",
         "render/simplify_subdivision_render": "Max subdivision", "render/simplify_child_particles_render": "Child particles", "cycles/ao_bounces_render": "Bounces before fast GI"}
CAMERA = ["type", "lens?type=PERSP", "ortho_scale?type=ORTHO", "sensor_width", "shift_x", "shift_y", "clip_start", "clip_end"]
DOF = ["use_dof", "focus_distance?use_dof=1", "aperture_fstop?use_dof=1", "aperture_blades?use_dof=1", "aperture_rotation?use_dof=1", "aperture_ratio?use_dof=1"]
UNIT = {"ANGLE": "°", "DISTANCE": "m", "DISTANCE_CAMERA": "mm", "POWER": "W", "PERCENTAGE": "%", "TEMPERATURE": "K", "COLOR_TEMPERATURE": "K", "TIME": "s", "TIME_ABSOLUTE": "s", "PIXEL": "px"}


def _roots(s):
    return {"render": s.render, "cycles": s.cycles, "view": s.view_settings, "display": s.display_settings, "image": s.render.image_settings, "curves": s.cycles_curves,
            "workbench": s.display, "shading": s.display.shading}


def _target(s, i):
    """The object and property behind an id, or None when this file does not have it."""
    root, _, rest = i.partition("/")
    if root in _roots(s): o, p = _roots(s)[root], rest
    else:
        name, _, p = rest.rpartition("/")
        if root in ("camera", "dof"):
            x = s.objects.get(name)
            if not x or x.type != "CAMERA": return None
            o = x.data if root == "camera" else x.data.dof
        elif root == "light":
            x = s.objects.get(name)
            if not x or x.type != "LIGHT": return None
            o = x if p == "hide_render" else x.data
        elif root == "collection": o = next((c for c in s.collection.children_recursive if c.name == name), None)
        else: return None
    return (o, p) if o and p in o.bl_rna.properties else None


def _background(s):
    n = s.world and s.world.node_tree and next((n for n in s.world.node_tree.nodes if n.type == "BACKGROUND"), None)
    return n.inputs["Strength"] if n and not n.inputs["Strength"].is_linked else None


def _moving(block):
    """Property paths that keyframes or drivers control: changing them would have no effect."""
    a = getattr(block, "animation_data", None)
    if not a: return set()
    acts = [a.action] + [x.action for t in a.nla_tracks for x in t.strips]
    return {f.data_path for act in acts if act for l in act.layers for st in l.strips for b in st.channelbags for f in b.fcurves} | {d.data_path for d in a.drivers}


def _srgb(c): return "#" + "".join(f"{round(255 * min(1, max(0, 12.92 * x if x <= .0031308 else 1.055 * x ** (1 / 2.4) - .055))):02x}" for x in c[:3])
def _linear(h): return [x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in (int(h[k:k + 2], 16) / 255 for k in (1, 3, 5))]


def _options(o, p, prop):
    out = [{"value": e.identifier, "label": e.name, "help": e.description} for e in prop.enum_items]
    try: setattr(o, p, "__none__")          # lists built at run time are only named in this error
    except TypeError as e:
        import ast
        names = ast.literal_eval("[" + str(e).split("not found in (", 1)[1].rsplit(")", 1)[0] + "]")
        known = {x["value"]: x for x in out}; out = [known.get(n, {"value": n, "label": n, "help": ""}) for n in names]
    if p == "denoiser":                     # this Mac has no OptiX, the Colab GPUs do
        out = [{"value": "OPENIMAGEDENOISE", "label": "OpenImageDenoise", "help": "Best quality"}, {"value": "OPTIX", "label": "OptiX", "help": "Faster on NVIDIA GPUs"}]
    return out


def _finite(x): return None if x is None or abs(x) > 1e9 else x


def _item(s, spec, label=None, help=None, prefix=""):
    i, _, need = spec.partition("?"); i = prefix + i
    t = _target(s, i)
    if not t: return None
    o, p = t; prop = o.bl_rna.properties[p]; v = getattr(o, p); root = i.split("/")[0]
    kind = {"BOOLEAN": "bool", "INT": "int", "FLOAT": "float", "ENUM": "enum"}[prop.type]
    d = {"id": i, "label": label or LABEL.get(i) or prop.name, "help": help or prop.description, "type": kind, "value": v}
    if kind in ("int", "float"):
        if getattr(prop, "is_array", False): d.update(type="color", value=_srgb(v))
        else:
            k = math.degrees if prop.subtype == "ANGLE" else float if kind == "float" else int
            lim = {a: _finite(getattr(prop, b)) for a, b in (("min", "hard_min"), ("max", "hard_max"), ("soft_min", "soft_min"), ("soft_max", "soft_max"))}
            d.update(value=round(k(v), 5) if kind == "float" else v, unit=UNIT.get(prop.subtype) or ("s" if p == "time_limit" else None),
                     **{a: x if x is None else round(k(x), 3 if prop.subtype == "ANGLE" else 5) if kind == "float" else k(x) for a, x in lim.items()})
            if kind == "float": d["digits"] = min(4, max(1, prop.precision))
    elif kind == "enum": d["options"] = _options(o, p, prop)
    if p == "aperture_blades": d["help"] = "0 for a round blur, or 3 to 16 for a shaped one"
    if p == "energy": d["unit"] = "W/m²" if o.type == "SUN" else "W"
    if p == "hide_render": d.update(label=label or "Visible", help=help or "Show this in the render", value=not v)
    if need:
        a, b = need.split("="); d["needs"] = {"id": prefix + a, "value": True if b == "1" else b}
    owner = o.id_data
    if root in ("workbench", "shading"): d["animated"] = False    # Blender has no animation paths for these
    else: d["animated"] = (o.path_from_id() + "." if o != owner else "") + p in _moving(owner)
    return d


def describe(s):
    groups = []
    for gid, label, body in CATALOG:
        secs = []
        if body == "cameras":
            cams = [o for o in s.objects if o.type == "CAMERA"]; marked = any(m.camera for m in s.timeline_markers)
            if cams and s.camera:
                secs.append(("Camera", [{"id": "scene/camera", "label": "Active camera", "help": "The camera used for the render", "type": "enum", "value": s.camera.name, "options": [{"value": c.name, "label": c.name, "help": ""} for c in cams], "animated": marked}]))
            for c in cams:
                for name, root, props in (("Lens", "camera", CAMERA), ("Depth of field", "dof", DOF)):
                    secs.append((name, [_item(s, p, prefix=f"{root}/{c.name}/") for p in props], {"id": "scene/camera", "value": c.name}))
        elif body == "lights":
            b = _background(s)
            if b: secs.append(("World", [{"id": "world/strength", "label": "World strength", "help": "Brightness of the background light", "type": "float", "value": round(b.default_value, 5), "min": 0, "max": None, "soft_min": 0, "soft_max": 10, "digits": 3, "unit": None,
                                                 "animated": bool(_moving(s.world.node_tree))}]))
            secs += [(o.name, [_item(s, f"light/{o.name}/{p}", n) for p, n in (("hide_render", "On"), ("energy", "Power"), ("exposure", "Exposure"), ("color", "Color"))]) for o in s.objects if o.type == "LIGHT"]
        elif body == "collections":
            secs.append(("Collections", [_item(s, f"collection/{c.name}/hide_render", c.name) for c in s.collection.children_recursive]))
        else: secs = [(n, [_item(s, i) for i in ids]) for n, ids in body]
        secs = [{"label": x[0], "show": x[2] if len(x) > 2 else None, "items": [i for i in x[1] if i]} for x in secs]
        secs = [x for x in secs if x["items"]]
        if secs: groups.append({"id": gid, "label": label, "sections": secs})
    for i in (i for g in groups for x in g["sections"] for i in x["items"]):
        if i["id"] == "cycles/denoising_use_gpu": i["value"] = True    # Nimbus's default, whatever the file says (see use_gpu)
    return groups


def apply(s, changes):
    """Set {id: value}. Values were checked against `describe` first. Raises when one cannot be set."""
    first = ("scene/camera", "display/display_device", "view/view_transform", "image/color_mode")    # these decide what later ones allow
    for i in sorted(changes, key=lambda i: (first.index(i) if i in first else 9, i)):
        v = changes[i]
        if i == "scene/camera": s.camera = s.objects[v]; continue
        if i == "world/strength": _background(s).default_value = v; continue
        t = _target(s, i)
        if not t: raise ValueError(f"This file has no setting {i}.")
        o, p = t; prop = o.bl_rna.properties[p]
        if p == "hide_render": v = not v
        elif prop.type == "FLOAT": v = _linear(v) + list(getattr(o, p))[3:] if getattr(prop, "is_array", False) else math.radians(v) if prop.subtype == "ANGLE" else v
        try: setattr(o, p, v)
        except TypeError: raise ValueError(f"{prop.name} cannot be {v} in this file.")
