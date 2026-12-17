"""Entry point: python -m transfer [options]"""
import ctypes, logging, os, signal, ssl, sys, time
from logging.handlers import RotatingFileHandler
from http.server import ThreadingHTTPServer
from . import config, storage
from .auth import Auth
from .handler import Handler
from .network import local_ip


class Server(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"
    tls = None
    daemon_threads = False   # let chunks in progress finish on shutdown

    def __init__(self, cfg, auth):
        self.cfg, self.auth = cfg, auth
        self.tickets, self.started = {}, time.monotonic()
        super().__init__((cfg.host, cfg.port), Handler)

    def get_request(self):
        sock, addr = super().get_request()
        if self.tls:   # handshake happens later, in the request's own thread
            sock.settimeout(120)
            sock = self.tls.wrap_socket(sock, server_side=True, do_handshake_on_connect=False)
        return sock, addr


def main():
    cfg = config.load()
    try:
        storage.prepare(cfg.dest)
        cfg.pin_file.parent.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(level=logging.INFO, format="time=%(asctime)s level=%(levelname)s %(message)s",
                            handlers=[logging.StreamHandler(), RotatingFileHandler(
                                cfg.pin_file.with_name("transfer.log"), maxBytes=1_000_000, backupCount=3, encoding="utf-8")])
        storage.clean_stale(cfg.dest)
        auth = Auth(cfg.pin_file, cfg.pin)
        server = Server(cfg, auth)
        if cfg.cert:
            server.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            server.tls.load_cert_chain(cfg.cert, cfg.key)
    except (OSError, ValueError) as e:
        print("Cannot start:", e)
        sys.exit(2)
    host = local_ip() if cfg.host == "0.0.0.0" else cfg.host
    print(f"\nOn your phone open:  {'https' if cfg.cert else 'http'}://{host}:{cfg.port}")
    print(f"New PIN (shown only once): {auth.new_pin}" if auth.new_pin else "PIN: unchanged (delete pin.hash to get a new one)")
    print(f"Saving to: {cfg.dest}\n")
    def stop(*_):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, stop)
    awake = ctypes.windll.kernel32.SetThreadExecutionState if os.name == "nt" else lambda _: None
    try:
        awake(0x80000001)   # no sleep while serving
        server.serve_forever()
    except KeyboardInterrupt:
        logging.getLogger("transfer").info("event=shutdown")
    finally:
        server.server_close()
        awake(0x80000000)


if __name__ == "__main__":
    main()
