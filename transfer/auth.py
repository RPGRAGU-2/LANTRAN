"""PIN stored as a salted hash, with per-device lockout."""
import hashlib, secrets, threading, time

MAX_FAILS, LOCKOUT = 5, 300


def _hash(pin, salt):
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, 300_000)


class Auth:
    def __init__(self, pin_file, pin=None, clock=time.monotonic):
        self.clock, self.lock = clock, threading.Lock()
        self.fails, self.good, self.new_pin = {}, None, None
        old = pin_file.with_name("pin.txt")   # from earlier versions
        if not pin and pin_file.exists():
            salt, digest = pin_file.read_text().split(":")
            self.salt, self.digest = bytes.fromhex(salt), bytes.fromhex(digest)
        else:
            if not pin:
                pin = self.new_pin = f"{secrets.randbelow(10**8):08d}"
            self.salt = secrets.token_bytes(16)
            self.digest = _hash(pin, self.salt)
            pin_file.write_text(f"{self.salt.hex()}:{self.digest.hex()}")
        old.unlink(missing_ok=True)

    def check(self, given, ip):
        """Return 200, 403 (wrong) or 429 (locked out)."""
        with self.lock:
            count, since = self.fails.get(ip, (0, 0))
            if count >= MAX_FAILS:
                if self.clock() - since < LOCKOUT:
                    return 429
                count = 0
            fast = hashlib.sha256(given.encode()).digest()
            if fast != self.good:   # slow hash only until the PIN has been seen
                if not secrets.compare_digest(_hash(given, self.salt), self.digest):
                    self.fails[ip] = (count + 1, self.clock())
                    return 403
                self.good = fast
            self.fails.pop(ip, None)
            return 200
