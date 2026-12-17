"""Everything that touches files on disk."""
import hashlib, os, re, shutil, threading, zlib
from pathlib import Path
from .config import DEST, TEMP, TYPES, MIN_FREE

LOCK = threading.Lock()


class TransferError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def prepare():
    for folder in [*TYPES, "Documents", TEMP.name]:
        (DEST / folder).mkdir(parents=True, exist_ok=True)


def safe_name(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .") or "file"
    if re.match(r"(?i)^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", name):
        name = "_" + name
    stem, ext = os.path.splitext(name)
    return stem[:150] + ext[:20]


def target(name, size, mtime):
    """Return (final path, already there). Never overwrites a different file."""
    ext = Path(name).suffix.lower().lstrip(".")
    folder = next((k for k, v in TYPES.items() if ext in v.split()), "Documents")
    path = DEST / folder / name
    n = 1
    while path.exists():
        st = path.stat()
        if st.st_size == size and abs(st.st_mtime - mtime) < 2:
            return path, True
        path = DEST / folder / f"{Path(name).stem} ({n}){Path(name).suffix}"
        n += 1
    return path, False


class Upload:
    def __init__(self, name, size, mtime):
        self.name, self.size, self.mtime = safe_name(name), size, mtime
        key = hashlib.sha256(f"{self.name}|{size}|{mtime}".encode()).hexdigest()[:24]
        self.part = TEMP / key

    def offset(self):
        return self.part.stat().st_size if self.part.exists() else 0

    def status(self):
        return {"done": target(self.name, self.size, self.mtime)[1], "offset": self.offset()}

    def append(self, data, offset, crc):
        """Add one chunk. Returns (HTTP code, reply)."""
        if zlib.crc32(data) != crc:
            raise TransferError(500, "chunk damaged in transit")
        with LOCK:
            have = self.offset()
            if offset != have:
                return 409, {"offset": have, "done": False}
            if have + len(data) > self.size:
                self.part.unlink(missing_ok=True)
                raise TransferError(500, "size mismatch, restarting")
            if shutil.disk_usage(DEST).free < len(data) + MIN_FREE:
                raise TransferError(507, "PC disk is almost full")
            with open(self.part, "ab") as f:
                f.write(data)
            have += len(data)
            if have == self.size:
                final = target(self.name, self.size, self.mtime)[0]
                os.replace(self.part, final)
                os.utime(final, (self.mtime, self.mtime))
                print("Received", final.relative_to(DEST))
        return 200, {"offset": have, "done": have == self.size}
