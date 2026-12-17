import json, os, tempfile, threading, unittest, zlib
from collections import namedtuple
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from transfer import storage
from transfer.__main__ import Server
from transfer.auth import Auth
from transfer.config import Config

PIN = "12345678"


class TransferTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dest = Path(tmp.name)
        storage.prepare(self.dest)
        cfg = Config(self.dest, "127.0.0.1", 0, 0, self.dest / "pin.hash")
        self.server = Server(cfg, Auth(cfg.pin_file, PIN))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def call(self, route, data=None, pin=PIN, **params):
        q = {"name": "a.txt", "size": 6, "mtime": 1000000, **params}
        q = {k: v for k, v in q.items() if v is not None}
        url = f"http://127.0.0.1:{self.server.server_port}/{route}?{urlencode(q)}"
        req = Request(url, data, {"X-PIN": pin}, method="GET" if data is None else "PUT")
        try:
            with urlopen(req) as r:
                return r.status, json.load(r)
        except HTTPError as e:
            return e.code, json.load(e)

    def put(self, data, offset=0, **kw):
        kw.setdefault("crc", zlib.crc32(data))
        return self.call("upload", data, offset=offset, **kw)

    def test_sanitize(self):
        self.assertEqual(storage.safe_name("CON.txt"), "_CON.txt")
        self.assertEqual(storage.safe_name("a:b?.jpg"), "a_b_.jpg")
        for bad in ("", "..", "../x", "a\\b"):
            with self.assertRaises(storage.TransferError):
                storage.safe_name(bad)

    def test_resume(self):
        self.put(b"abc")
        self.assertEqual(self.call("status")[1]["offset"], 3)
        self.assertEqual(self.put(b"abc")[0], 409)
        self.assertTrue(self.put(b"def", 3)[1]["done"])
        self.assertEqual((self.dest / "Documents/a.txt").read_bytes(), b"abcdef")

    def test_crc_failure(self):
        self.assertEqual(self.put(b"abc", crc=1)[0], 500)
        self.assertEqual(self.call("status")[1]["offset"], 0)

    def test_duplicates_never_overwrite(self):
        self.put(b"abcdef")
        self.assertTrue(self.call("status")[1]["done"])
        self.put(b"ghijkl", mtime=9000000)
        docs = self.dest / "Documents"
        self.assertEqual((docs / "a.txt").read_bytes(), b"abcdef")
        self.assertEqual((docs / "a (1).txt").read_bytes(), b"ghijkl")

    def test_without_hard_links(self):
        with mock.patch("os.link", side_effect=OSError):
            self.assertEqual(self.put(b"abcdef")[0], 200)
        self.assertEqual((self.dest / "Documents/a.txt").read_bytes(), b"abcdef")

    def test_disk_limit(self):
        usage = namedtuple("U", "total used free")(1, 1, 0)
        with mock.patch("shutil.disk_usage", return_value=usage):
            self.assertEqual(self.put(b"abc")[0], 507)

    def test_invalid_parameters(self):
        for bad in ({"size": "x"}, {"size": -1}, {"mtime": None}, {"name": "../a"}, {"name": None}):
            self.assertEqual(self.call("status", **bad)[0], 400, bad)
        self.assertEqual(self.put(b"abc", offset="x")[0], 400)
        self.assertEqual(self.put(b"abc", crc=None)[0], 400)

    def test_lockout_and_hashed_pin(self):
        self.assertNotIn(PIN, (self.dest / "pin.hash").read_text())
        for _ in range(5):
            self.assertEqual(self.put(b"abc", pin="0")[0], 403)
        self.assertEqual(self.put(b"abc")[0], 429)

    def test_tampered_partial(self):
        self.put(b"abc")
        part = [p for p in (self.dest / ".partial").iterdir() if not p.suffix][0]
        part.write_bytes(b"xyz")
        self.assertEqual(self.call("status")[1]["offset"], 0)

    def test_list_download_health(self):
        self.put(b"abcdef")
        self.assertEqual(self.call("health")[1]["status"], "ok")
        self.assertEqual(self.call("files")[1]["files"], ["Documents/a.txt"])
        url = self.call("ticket", path="Documents/a.txt")[1]["url"]
        with urlopen(f"http://127.0.0.1:{self.server.server_port}{url}") as r:
            self.assertEqual(r.read(), b"abcdef")
        self.assertEqual(self.call("ticket", path="../pin.hash")[0], 404)


if __name__ == "__main__":
    unittest.main()
