# Wi-Fi File Transfer
Move files between a phone and a PC on the same network, using the phone's browser. Python 3.9+, no other dependencies.

## Install and run
- Windows: install Python (tick "Add to PATH"), double-click `start.bat`. Run `autostart.bat` once to start at login.
- Linux/macOS: `python3 -m transfer`
- As a command: `pip install .` then `wifi-transfer` (data goes to `~/wifi-transfer`, or `WFT_HOME`).

Open the shown address on your phone. The PIN is shown once; delete `pin.hash` to get a new one. Stop with Ctrl+C.

## Options
`--dest --host --port --min-free-mb --pin --cert --key`, or `WFT_DEST`, `WFT_PORT` and so on.

## Firewall
- Windows: allow Python on private networks only.
- Ubuntu (ufw): `sudo ufw allow from 192.168.1.0/24 to any port 8000 proto tcp` (use your subnet).
- macOS: allow incoming connections for Python when asked.

## Files
Uploads go to `Received/Photos`, `Videos`, `Music` or `Documents`. Existing files are never overwritten. Unfinished uploads stay in `Received/.partial` and are removed at startup after 7 days. Logs are in `transfer.log`.

## Endpoints
`GET /health /files /status /ticket /download`, `PUT /upload`. All except the page and ticketed downloads need the `X-PIN` header.

## Security limits
- Plain HTTP is unencrypted. Use `--cert` and `--key` (for example from mkcert) for HTTPS.
- Anyone with the PIN can list and download everything received.
- "Remember on this device" stores the PIN in the browser.
- Partial-file checksums catch corruption and accidental changes, not a deliberate attacker with access to the PC.
- Never expose the port to the internet.

## Troubleshooting
- Page will not load: same Wi-Fi, firewall rule, no guest network or VPN.
- Port in use: close the other copy or use `--port 8001`.
- Locked out: wait 5 minutes.
- Upload stops: keep the phone screen on; choose the same file again to resume.

## Tests
`python -m unittest discover tests` or `pytest`
