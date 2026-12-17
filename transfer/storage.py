"""Everything that touches files on disk."""
import hashlib, json, logging, os, re, shutil, time, zlib
from contextlib import contextmanager
from pathlib import Path
from .config import TYPES

log = logging.getLogger("transfer")


class TransferError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def prepare(dest):
    for folder in [*TYPES, "Documents", ".partial"]:
        (dest / folder).mkdir(parents=True, exist_ok=True)


@contextmanager
def locked(path):
    """One lock per upload, across threads and processes."""
    with open(path, "a+b") as f:
        if os.name == "nt":
            import msvcrt
            while True:
                f.seek(0)
                try:
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    time.sleep(0.1)
            try:
                yield
            finally:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX)
            yield


def clean_stale(dest, days=7):
    for p in (dest / ".partial").iterdir():
        if time.time() - p.stat().st_mtime > days * 86400:
            p.unlink(missing_ok=True)
            log.info("event=stale_removed file=%s", p.name)


def safe_name(name):
    if name in ("", ".", "..") or len(name) > 255 or re.search(r"[/\\\x00]", name):
        raise TransferError(400, "invalid file name")
    name = re.sub(r'[<>:"|?*\x01-\x1f]', "_", name).strip(" .") or "file"
    if re.match(r"(?i)^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", name):
        name = "_" + name
    stem, ext = os.path.splitext(name)
    ext = ext[:20]
    while len((stem + ext).encode("utf-8", "replace")) > 200:   # Linux/macOS byte limit
        stem = stem[:-1]
    return stem + ext


def candidates(dest, name, size, mtime):
    """Yield (path, is_same_file) for name, 'name (1)', 'name (2)'..."""
    ext = Path(name).suffix.lower().lstrip(".")
    folder = next((k for k, v in TYPES.items() if ext in v.split()), "Documents")
    path, n = dest / folder / name, 1
    while True:
        try:
            st = path.stat()
            yield path, st.st_size == size and abs(st.st_mtime - mtime) < 2
        except FileNotFoundError:
            yield path, False
        path = dest / folder / f"{Path(name).stem} ({n}){Path(name).suffix}"
        n += 1


def publish(part, dest, name, size, mtime):
    """Move a finished upload into place without ever overwriting a file."""
    os.utime(part, (mtime, mtime))
    for path, same in candidates(dest, name, size, mtime):
        if same:
            break
        try:
            os.link(part, path)   # atomic, fails if the name is taken
        except FileExistsError:
            continue
        except OSError:           # drive without hard links (e.g. exFAT)
            try:
                out = open(path, "xb")
            except FileExistsError:
                continue
            try:
                with out, open(part, "rb") as src:
                    shutil.copyfileobj(src, out)
                os.utime(path, (mtime, mtime))
            except BaseException:
                path.unlink(missing_ok=True)
                raise
        break
    part.unlink()
    return path


class Upload:
    def __init__(self, cfg, name, size, mtime):
        self.cfg, self.name, self.size, self.mtime = cfg, safe_name(name), size, mtime
        key = f"{name}|{size}|{mtime}".encode("utf-8", "replace")
        self.part = cfg.dest / ".partial" / hashlib.sha256(key).hexdigest()[:24]

    def load(self, deep=False):
        """Return (verified offset, chunk list). Bad partials are discarded."""
        meta = self.part.with_suffix(".json")
        try:
            m = json.loads(meta.read_text())
            if [m["name"], m["size"], m["mtime"]] != [self.name, self.size, self.mtime]:
                raise ValueError("metadata mismatch")
            chunks = m["chunks"]
            total = sum(n for n, _ in chunks)
            if self.part.stat().st_size < total:
                raise ValueError("partial file is short")
            os.truncate(self.part, total)   # drop bytes written but never recorded
            if deep:
                with open(self.part, "rb") as f:
                    if any(zlib.crc32(f.read(n)) != c for n, c in chunks):
                        raise ValueError("chunk checksum mismatch")
            return total, chunks
        except (OSError, ValueError, KeyError, TypeError) as e:
            if self.part.exists() or meta.exists():
                log.warning("event=partial_discarded name=%r reason=%r", self.name, str(e))
            self.discard()
            return 0, []

    def discard(self):
        self.part.unlink(missing_ok=True)
        self.part.with_suffix(".json").unlink(missing_ok=True)

    def save(self, chunks):
        tmp = self.part.with_suffix(".tmp")
        tmp.write_text(json.dumps({"name": self.name, "size": self.size, "mtime": self.mtime, "chunks": chunks}))
        os.replace(tmp, self.part.with_suffix(".json"))

    def status(self):
        for path, same in candidates(self.cfg.dest, self.name, self.size, self.mtime):
            if same or not path.exists():
                break
        with locked(self.part.with_suffix(".lock")):
            return {"done": same, "offset": self.load(deep=True)[0]}

    def append(self, data, offset, crc):
        if zlib.crc32(data) != crc:
            raise TransferError(500, "chunk damaged in transit")
        with locked(self.part.with_suffix(".lock")):
            have, chunks = self.load()
            if offset != have:
                return 409, {"offset": have, "done": False}
            if have + len(data) > self.size:
                raise TransferError(400, "chunk exceeds file size")
            if shutil.disk_usage(self.cfg.dest).free < len(data) + self.cfg.min_free:
                raise TransferError(507, "PC disk is almost full")
            with open(self.part, "ab") as f:
                f.write(data)
            if data:
                chunks.append([len(data), crc])
                have += len(data)
            self.save(chunks)
            if have == self.size:
                if self.load(deep=True)[0] != self.size:
                    return 409, {"offset": 0, "done": False}
                path = publish(self.part, self.cfg.dest, self.name, self.size, self.mtime)
                self.discard()
                log.info("event=received name=%r size=%d", path.name, self.size)
        return 200, {"offset": have, "done": have == self.size}


def list_files(dest):
    return sorted(p.relative_to(dest).as_posix() for folder in [*TYPES, "Documents"]
                  for p in (dest / folder).rglob("*") if p.is_file())


def resolve(dest, rel):
    if rel not in list_files(dest):   # only listed files, so no path traversal
        raise TransferError(404, "file not found")
    path = (dest / rel).resolve()
    if dest.resolve() not in path.parents:
        raise TransferError(404, "file not found")
    return path
