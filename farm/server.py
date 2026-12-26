"""Local web server. Only this Mac can reach it, and only its own page can send actions."""
import hashlib, json, mimetypes, os, re, secrets, shutil, threading, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .jobs import BadRequest, Farm
from .preview import render_preview, start_build
from .scene import read_scene

WEB = os.path.realpath(os.path.join(os.path.dirname(__file__), "..", "web"))
MAX_UPLOAD = 8 * 1024**3
CSP = "default-src 'self'; img-src 'self' blob: data:; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"


def make_server(farm: Farm, port=8420, reader=read_scene, previewer=render_preview, builder=start_build):
    reading = threading.Lock()              # one Blender at a time, except a build, which would block uploads for minutes
    built = os.path.join(farm.data, "preview"); shutil.rmtree(built, ignore_errors=True)
    build = {}                              # the one preview build: id, file_id, first, last, proc, cancelled
    building = threading.RLock()

    def stop_build():
        with building:
            if build and build["proc"] and build["proc"].poll() is None:
                build["proc"].kill(); build["proc"].wait(); build["cancelled"] = True

    def build_status():
        with building:
            if not build: return {}
            running = bool(build["proc"]) and build["proc"].poll() is None
            have = set(os.listdir(os.path.join(built, build["id"])))
            done = 0        # ready from the first frame on, without a gap
            while build["first"] + done <= build["last"] and f"{build['first'] + done}.jpg" in have: done += 1
            failed = not running and not build["cancelled"] and done < build["last"] - build["first"] + 1
            return {**{k: build[k] for k in ("id", "file_id", "first", "last")}, "done": done, "running": running,
                    "error": "Blender could not build the whole preview." if failed else None}

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        def log_message(self, *a): pass

        def head(self, code, ctype, length, **extra):
            self.send_response(code)
            for k, v in {"Content-Type": ctype, "Content-Length": str(length), "Content-Security-Policy": CSP,
                         "X-Content-Type-Options": "nosniff", "Cache-Control": "no-cache", **{k.replace("_", "-"): v for k, v in extra.items()}}.items():
                self.send_header(k, v)
            self.end_headers()

        def send(self, obj, code=200):
            b = json.dumps(obj).encode()
            if code >= 400: self.close_connection = True    # the body may not have been read
            self.head(code, "application/json", len(b)); self.wfile.write(b)

        def file(self, path, ctype=None, **headers):
            try: f = open(path, "rb")
            except (FileNotFoundError, IsADirectoryError): return self.send({"error": "Not found."}, 404)
            with f:
                size = os.fstat(f.fileno()).st_size; a, b, code, extra = 0, size - 1, 200, {"Accept_Ranges": "bytes", **headers}
                m = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
                if m and any(m.groups()):
                    if m[1]: a = int(m[1]); b = min(int(m[2]), b) if m[2] else b
                    else: a = max(0, size - int(m[2]))
                    if a > b: return self.head(416, "text/plain", 0, Content_Range=f"bytes */{size}")
                    code = 206; extra["Content_Range"] = f"bytes {a}-{b}/{size}"
                self.head(code, ctype or mimetypes.guess_type(path)[0] or "application/octet-stream", b - a + 1, **extra)
                f.seek(a); left = b - a + 1
                while left > 0 and (c := f.read(min(1 << 20, left))): self.wfile.write(c); left -= len(c)

        def local(self):
            """Blocks other websites: wrong Host (DNS rebinding) or wrong Origin (cross-site posts)."""
            ok = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
            o = self.headers.get("Origin")
            if self.headers.get("Host") in ok and (o is None or o.removeprefix("http://") in ok): return True
            self.send({"error": "Not allowed."}, 403); return False

        def do_GET(self):
            if not self.local(): return
            path = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)
            try:
                if path == "/api/state": return self.send(farm.state())
                if path == "/api/build": return self.send(build_status())
                if m := re.fullmatch(r"/api/build/([0-9a-f]+)/(\d{1,7})\.jpg", path):
                    # a new build gets a new id, so a frame never changes and the browser may keep it
                    return self.file(os.path.join(built, m[1], m[2] + ".jpg"), Cache_Control="max-age=86400")
                if m := re.fullmatch(r"/api/files/([0-9a-f]+)", path): return self.send(farm.file(m[1]))
                if m := re.fullmatch(r"/api/jobs/([0-9a-f]+)/(?:frames/(\d{1,5})\.png|(video))", path):
                    with farm.cv: j = farm.job(m[1]); p = os.path.join(farm.out(j), "video.mp4") if m[3] else farm.frame(j, int(m[2]))
                    return self.file(p)
                p = os.path.realpath(os.path.join(WEB, path.lstrip("/") or "index.html"))
                if os.path.commonpath([p, WEB]) != WEB: return self.send({"error": "Not found."}, 404)
                self.file(p, "text/javascript" if p.endswith(".js") else None)
            except BadRequest as e: self.send({"error": str(e)}, 404)
            except (BrokenPipeError, ConnectionResetError): self.close_connection = True

        def do_POST(self):
            if not self.local(): return
            u = urllib.parse.urlsplit(self.path)
            try:
                size = int(self.headers.get("Content-Length") or 0)
                if u.path == "/api/files": return self.upload(size, urllib.parse.parse_qs(u.query).get("name", [""])[0])
                if size > 100_000: raise BadRequest("That request is too large.")
                d = json.loads(self.rfile.read(size) or b"{}")
                if not isinstance(d, dict): raise BadRequest("That request is not valid.")
                if u.path == "/api/preview": return self.preview(d)
                if u.path == "/api/build": return self.build(d)
                if u.path == "/api/build/cancel": stop_build(); return self.send(build_status())
                if u.path == "/api/jobs": farm.add_job(d)
                elif u.path == "/api/queue": farm.set_queue(d.get("running"))
                elif u.path == "/api/gpu/stop": farm.stop_gpu()
                elif u.path == "/api/prefs": farm.set_prefs(d)
                elif m := re.fullmatch(r"/api/jobs/([0-9a-f]+)/([a-z]+)", u.path): farm.act(m[1], m[2], d)
                else: return self.send({"error": "Not found."}, 404)
                self.send(farm.state())
            except BadRequest as e: self.send({"error": str(e)}, 400)
            except ValueError: self.send({"error": "That request is not valid."}, 400)
            except (BrokenPipeError, ConnectionResetError): self.close_connection = True

        def preview(self, d):
            spec = farm.preview_spec(d)
            # never queue: abandoned previews would hold up uploads for minutes
            if not reading.acquire(blocking=False): raise BadRequest("Blender is still busy. Try again in a moment.")
            try: image = previewer(farm.blend(d["file_id"]), spec)
            except ValueError as e: raise BadRequest(str(e))
            finally: reading.release()
            self.send({"image": image})

        def build(self, d):
            spec = farm.build_spec(d)
            # everything that changes a picture names the folder, so moving In or Out keeps the frames already made
            look = {k: v for k, v in spec.items() if k not in ("frame", "last", "frame_start", "frame_end", "gpu", "video", "preview")}
            bid = hashlib.sha1(json.dumps([d["file_id"], look], sort_keys=True).encode()).hexdigest()[:12]
            with building:
                stop_build(); build.clear()
                out = os.path.join(built, bid); os.makedirs(out, exist_ok=True)
                # ponytail: only the latest look is kept, so switching a setting back builds again
                for other in os.listdir(built):
                    if other != bid: shutil.rmtree(os.path.join(built, other), ignore_errors=True)
                proc = None
                if any(not os.path.exists(os.path.join(out, f"{n}.jpg")) for n in range(spec["frame"], spec["last"] + 1)):
                    try: proc = builder(farm.blend(d["file_id"]), spec, out)
                    except ValueError as e: raise BadRequest(str(e))
                build.update(id=bid, file_id=d["file_id"], first=spec["frame"], last=spec["last"], proc=proc, cancelled=False)
                self.send(build_status())

        def upload(self, size, name):
            name = os.path.basename(name.replace("\\", "/"))[:120]
            if not name.lower().endswith(".blend"): raise BadRequest("Choose a .blend file.")
            if not 0 < size <= MAX_UPLOAD: raise BadRequest("This file is empty or larger than 8 GB.")
            if shutil.disk_usage(farm.data).free < size + 2e9: raise BadRequest("There is not enough disk space for this file.")
            fid = secrets.token_hex(6); path = farm.blend(fid); ok = False
            try:
                with open(path, "wb") as f:
                    left = size
                    while left:
                        c = self.rfile.read(min(1 << 20, left))
                        if not c: raise BadRequest("The upload was interrupted.")
                        f.write(c); left -= len(c)
                try:
                    with reading: info = reader(path)
                except ValueError as e: raise BadRequest(str(e))
                ok = True
                self.send(farm.add_file(fid, name, size, info))
            finally:
                if not ok and os.path.exists(path): os.remove(path)

    class Server(ThreadingHTTPServer):
        request_queue_size = 128     # the default 5 drops connections when a page loads many frames
        def server_close(self): stop_build(); super().server_close()
    return Server(("127.0.0.1", port), H)
