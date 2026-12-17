"""Entry point: python -m transfer"""
import ctypes, os, sys
from http.server import ThreadingHTTPServer
from . import auth, storage
from .config import DEST, PORT
from .handler import Handler
from .network import local_ip


class Server(ThreadingHTTPServer):
    allow_reuse_address = False


def main():
    storage.prepare()
    try:
        server = Server(("0.0.0.0", PORT), Handler)
    except OSError as e:
        print(f"Cannot use port {PORT} (is it already running?): {e}")
        sys.exit(2)
    if os.name == "nt":   # keep the PC awake
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
    print(f"\nOn your phone open:  http://{local_ip()}:{PORT}\nPIN: {auth.PIN}\nSaving to: {DEST}\n")
    server.serve_forever()


main()
