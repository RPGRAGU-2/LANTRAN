"""Settings: command line options override WFT_* environment variables."""
import argparse, os
from dataclasses import dataclass
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
BASE = Path(os.environ.get("WFT_HOME") or (_ROOT if (_ROOT / "pyproject.toml").exists() else Path.home() / "wifi-transfer"))
PAGE_FILE = Path(__file__).parent / "web" / "index.html"
MAX_CHUNK = 16 * 1024 * 1024
TYPES = {   # folder: extensions; anything else goes to Documents
    "Photos": "jpg jpeg png gif heic heif webp bmp dng raw",
    "Videos": "mp4 mov mkv avi 3gp webm m4v",
    "Music": "mp3 m4a aac flac wav ogg opus wma",
}


@dataclass
class Config:
    dest: Path = BASE / "Received"
    host: str = "0.0.0.0"
    port: int = 8000
    min_free: int = 200 * 1024 * 1024
    pin_file: Path = BASE / "pin.hash"
    pin: str = None
    cert: str = None
    key: str = None


def load(argv=None, env=os.environ):
    p = argparse.ArgumentParser(prog="transfer")
    def opt(name, default, **kw):
        p.add_argument("--" + name, default=env.get("WFT_" + name.upper().replace("-", "_"), default), **kw)
    opt("dest", str(Config.dest))
    opt("host", Config.host)
    opt("port", Config.port, type=int)
    opt("min-free-mb", 200, type=int)
    opt("pin", None, help="8+ digits; the environment variable is safer")
    opt("cert", None)
    opt("key", None)
    a = p.parse_args(argv)
    if not 0 < a.port < 65536 or a.min_free_mb < 0:
        p.error("port or minimum free space out of range")
    if a.pin and not (a.pin.isdigit() and len(a.pin) >= 8):
        p.error("PIN must be at least 8 digits")
    if bool(a.cert) != bool(a.key):
        p.error("--cert and --key must be used together")
    return Config(Path(a.dest).expanduser().resolve(), a.host, a.port,
                  a.min_free_mb * 1024 * 1024, Config.pin_file, a.pin, a.cert, a.key)
