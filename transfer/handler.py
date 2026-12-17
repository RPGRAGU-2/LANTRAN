"""HTTP routes. To add a feature, write a method and register it in a route table."""
import json
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse
from . import auth
from .config import MAX_CHUNK, PAGE_FILE
from .storage import TransferError, Upload


class Handler(BaseHTTPRequestHandler):
    timeout = 120

    def log_message(self, *args):
        pass

    def reply(self, code, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def status(self, upload, query, data):
        return 200, upload.status()

    def upload(self, upload, query, data):
        return upload.append(data, int(query["offset"]), int(query["crc"]))

    GET_ROUTES = {"/status": status}
    PUT_ROUTES = {"/upload": upload}

    def do_GET(self):
        if urlparse(self.path).path == "/":
            return self.reply(200, PAGE_FILE.read_bytes(), "text/html")
        self.dispatch(self.GET_ROUTES)

    def do_PUT(self):
        self.dispatch(self.PUT_ROUTES)

    def dispatch(self, routes):
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 <= length <= MAX_CHUNK:
                raise TransferError(400, "bad chunk size")
            data = self.rfile.read(length)
            if not auth.check(self.headers.get("X-PIN", "")):
                raise TransferError(403, "wrong PIN")
            url = urlparse(self.path)
            route = routes.get(url.path)
            if not route:
                raise TransferError(404, "not found")
            if len(data) != length:
                raise TransferError(500, "incomplete chunk")
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            upload = Upload(q.get("name", ""), int(q["size"]), int(q["mtime"]) / 1000)
            self.reply(*route(self, upload, q, data))
        except Exception as e:
            print("Error:", e)
            try:
                self.reply(getattr(e, "code", 500), {"error": str(e)})
            except OSError:
                pass
