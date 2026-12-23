#!/usr/bin/env python3
"""Start Render Farm: python3 run.py, then open http://127.0.0.1:8420"""
import os, signal
from farm.jobs import Farm
from farm.server import make_server
from farm.worker import Simulator

if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__)); port = int(os.environ.get("FARM_PORT", 8420))
    farm = Farm(os.environ.get("FARM_DATA", os.path.join(here, "data")), Simulator())
    server = make_server(farm, port); farm.start()      # bind first: a second copy must not start a second queue
    signal.signal(signal.SIGTERM, lambda *a: (_ for _ in ()).throw(KeyboardInterrupt()))
    print(f"Render Farm: http://127.0.0.1:{port}", flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: print("Turning the GPU off", flush=True); farm.close()
