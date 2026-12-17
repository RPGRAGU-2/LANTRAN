"""PIN creation and checking."""
import secrets, threading, time
from .config import PIN_FILE

_lock = threading.Lock()


def load_pin():
    if not PIN_FILE.exists():
        PIN_FILE.write_text(f"{secrets.randbelow(10**6):06d}")
    return PIN_FILE.read_text().strip()


PIN = load_pin()


def check(given):
    ok = secrets.compare_digest(given.encode(), PIN.encode())
    if not ok:
        with _lock:
            time.sleep(2)   # slows down guessing
    return ok
