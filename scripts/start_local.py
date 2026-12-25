"""Start one local control plane; open browser only after genuine HTTP readiness."""
import argparse
import json
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))
from contestador import __version__

def health(port):
    try:
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:{port}/api/health",timeout=.5) as r:
            data=json.load(r)
            return (data.get("service")=="contestador" and data.get("version")==__version__
                    and data.get("instance_root")==str(ROOT)
                    and data.get("executor_inference")=="NOT_CHECKED_BY_HEALTH")
    except (OSError,ValueError):
        return False

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=8000)
    parser.add_argument("--no-browser",action="store_true")
    args=parser.parse_args()
    if health(args.port):
        if not args.no_browser: webbrowser.open(f"http://127.0.0.1:{args.port}")
        print("Existing Contestador server detected; no duplicate.")
        return 0
    with socket.socket() as sock:
        try: sock.bind(("127.0.0.1",args.port))
        except OSError:
            print("Port already occupied by an unknown service.")
            return 1
    root=Path(__file__).resolve().parent.parent
    process=subprocess.Popen([sys.executable,"-m","uvicorn","contestador.api.server:app","--host","127.0.0.1","--port",str(args.port)],cwd=root)
    try:
        deadline=time.monotonic()+15
        while not health(args.port):
            if process.poll() is not None or time.monotonic()>deadline:
                print("Server did not become ready.")
                return 1
            time.sleep(.25)
        print(f"Contestador ready: http://127.0.0.1:{args.port}",flush=True)
        if not args.no_browser: webbrowser.open(f"http://127.0.0.1:{args.port}")
        return process.wait()
    except KeyboardInterrupt:
        return 0
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=10)

if __name__=="__main__":
    raise SystemExit(main())
