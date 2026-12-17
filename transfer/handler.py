"""HTTP routes. To add a feature, write a method and register it in a route table."""
import ipaddress, json, logging, secrets, shutil, time
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, quote, urlparse
from .config import MAX_CHUNK, PAGE_FILE
from .storage import TransferError, Upload, list_files, resolve

log = logging.getLogger("transfer")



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

    def number(self, query, key, limit):
        value = query.get(key, "")
        if not (value.isascii() and value.isdigit() and len(value) < 17 and int(value) <= limit):
            raise TransferError(400, "missing or invalid " + key)
        return int(value)

    def file(self, q):
        size = self.number(q, "size", 10**12)
        mtime = self.number(q, "mtime", 4_102_444_800_000) / 1000
        return Upload(self.server.cfg, q.get("name", ""), size, mtime)

    def status(self, q, data):
        return 200, self.file(q).status()

    def upload(self, q, data):
        u = self.file(q)
        return u.append(data, self.number(q, "offset", u.size), self.number(q, "crc", 2**32 - 1))

    def health(self, q, data):
        return 200, {"status": "ok", "uptime": int(time.monotonic() - self.server.started),
                     "free": shutil.disk_usage(self.server.cfg.dest).free}

    def files(self, q, data):
        return 200, {"files": list_files(self.server.cfg.dest)}

    def ticket(self, q, data):
        path, token = resolve(self.server.cfg.dest, q.get("path", "")), secrets.token_urlsafe(24)
        self.server.tickets[token] = (path, time.monotonic() + 60)
        return 200, {"url": "/download?t=" + token}

    def download(self, token):
        path, expires = self.server.tickets.pop(token, (None, 0))
        if time.monotonic() > expires or not path.is_file():
            return self.reply(404, {"error": "link expired"})
        with open(path, "rb") as f:
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(path.stat().st_size))
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(path.name))
            self.end_headers()
            shutil.copyfileobj(f, self.wfile)

    GET_ROUTES = {"/status": status, "/health": health, "/files": files, "/ticket": ticket}
    PUT_ROUTES = {"/upload": upload}

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/":
            return self.reply(200, PAGE_FILE.read_bytes(), "text/html")
        if url.path == "/download":
            return self.download(parse_qs(url.query).get("t", [""])[0])
        self.dispatch(self.GET_ROUTES)

    def do_PUT(self):
        self.dispatch(self.PUT_ROUTES)

    def dispatch(self, routes):
        auth = self.server.auth
        try:
            raw = self.headers.get("Content-Length", "0")
            if not (raw.isascii() and raw.isdigit() and int(raw) <= MAX_CHUNK):
                raise TransferError(400, "bad chunk size")
            length, ip = int(raw), self.client_address[0]
            code = 403
            if ipaddress.ip_address(ip).is_private:
                code = auth.check(self.headers.get("X-PIN", ""), ip)
            if code != 200:
                left = length   # discard, so the phone receives the reply
                while left:
                    block = self.rfile.read(min(left, 65536))
                    if not block:
                        break
                    left -= len(block)
                raise TransferError(code, "too many attempts, wait 5 minutes" if code == 429 else "wrong PIN or network")
            data = self.rfile.read(length)
            url = urlparse(self.path)
            route = routes.get(url.path)
            if not route:
                raise TransferError(404, "not found")
            if len(data) != length:
                raise TransferError(400, "incomplete chunk")
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            self.reply(*route(self, q, data))
        except TransferError as e:
            log.warning("event=rejected ip=%s code=%d reason=%r", self.client_address[0], e.code, str(e))
            self.reply(e.code, {"error": str(e)})
        except Exception:
            log.exception("event=server_error")
            try:
                self.reply(500, {"error": "server error"})
            except OSError:
                pass
