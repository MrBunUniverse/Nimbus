#!/usr/bin/env python3
"""Start Nimbus: python3 run.py, then open http://127.0.0.1:8420"""
import os, signal, sys

if sys.version_info < (3, 12):
    sys.exit(f"Nimbus needs Python 3.12 or newer (found {sys.version.split()[0]}). Try: brew install python")

from farm.jobs import Farm
from farm.server import make_server
from farm.colab import Colab
from farm.worker import Simulator

if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__)); port = int(os.environ.get("FARM_PORT", 8420))
    fake = os.environ.get("FARM_SIMULATE") == "1"       # pretend GPU, no units, its own jobs
    farm = Farm(os.environ.get("FARM_DATA", os.path.join(here, "data-simulated" if fake else "data")), Simulator() if fake else Colab())
    server = make_server(farm, port); farm.start()      # bind first: a second copy must not start a second queue
    signal.signal(signal.SIGTERM, lambda *a: (_ for _ in ()).throw(KeyboardInterrupt()))
    print(f"Nimbus: http://127.0.0.1:{port}", flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: print("Turning the GPU off", flush=True); server.server_close(); farm.close()
