"""All settings live here."""
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DEST = BASE / "Received"
TEMP = DEST / ".partial"
PIN_FILE = BASE / "pin.txt"
PAGE_FILE = Path(__file__).parent / "web" / "index.html"
PORT = 8000
MAX_CHUNK = 16 * 1024 * 1024
MIN_FREE = 200 * 1024 * 1024
TYPES = {   # folder: extensions; anything else goes to Documents
    "Photos": "jpg jpeg png gif heic heif webp bmp dng raw",
    "Videos": "mp4 mov mkv avi 3gp webm m4v",
    "Music": "mp3 m4a aac flac wav ogg opus wma",
}
