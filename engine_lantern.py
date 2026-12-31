"""Lantern: runs lancore (radiance with its own built-in sing-box), Android: LanternCore.kt.

lancore serves SOCKS5 and HTTP on one 127.0.0.1 port, prints one JSON event per line and reads commands from
stdin (lancore/README.md). No Qt in this module."""
import json
import os
import subprocess
import sys
import threading

STOP_WAIT = 6.0      # lancore closes its tunnel first
CONNECT_LIMIT = 120  # seconds; longer than lancore's own 90 s, so that its error reaches the log


def clean_server(v) -> str:
    """A server tag from "locations"; "" = automatic."""
    v = str(v or "").strip()
    return v if v and len(v) <= 200 and v.isprintable() and not v.startswith("-") and v != "auto" else ""


def time_zone() -> str:
    """IANA name such as Asia/Tehran, or "" when it cannot be told (Windows has its own names)."""
    tz = os.environ.get("TZ", "").lstrip(":")
    if not tz and sys.platform.startswith("linux"):
        path = os.path.realpath("/etc/localtime")
        if "/zoneinfo/" in path:
            tz = path.split("/zoneinfo/", 1)[1]
    return tz if "/" in tz and not tz.startswith("/") else ""


def core_args(data_dir, port, server="", smart=False, ad_block=False, skip_direct=False, timezone=""):
    a = ["connect", "-data-dir", data_dir, "-port", str(port), "-routing", "smart" if smart else "full"]
    if timezone:
        a += ["-timezone", timezone]
    if ad_block:
        a.append("-ad-block")
    if skip_direct:
        a.append("-skip-direct")
    if server:
        a += ["-server", server]
    return a


class LanternCore:
    def __init__(self, exe, data_dir, log, env=None, creationflags=0):
        self.exe, self.data_dir, self.log = exe, data_dir, log
        self.env, self.creationflags = env, creationflags
        self.proc = None
        self.ready = False        # True while lancore reports "connected"
        self.failure = None       # error text of a "failed" status, e.g. a saved server that no longer exists
        self.locations = []       # [{tag, protocol, country, country_code, city}]
        self.server = None        # {tag, auto, country_code, city} of the server in use
        self.quota = None         # the last "datacap" event
        self._write = threading.Lock()

    @property
    def alive(self) -> bool:
        p = self.proc
        return p is not None and p.poll() is None

    def start(self, port, **options):
        """options: server, smart, ad_block, skip_direct (see core_args). Call once per instance."""
        os.makedirs(self.data_dir, mode=0o700, exist_ok=True)
        args = core_args(self.data_dir, port, timezone=time_zone(), **options)
        self.log("exec: lancore " + " ".join(args))
        self.proc = subprocess.Popen([self.exe] + args, cwd=self.data_dir, stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=self.env,
                                     creationflags=self.creationflags)
        threading.Thread(target=self._pump, args=(self.proc,), daemon=True).start()

    def send(self, cmd: str, **fields) -> bool:
        """Commands on stdin, read after the connection is up: select (tag), locations."""
        p = self.proc
        if p is None or p.stdin is None:
            return False
        try:
            with self._write:
                p.stdin.write((json.dumps(dict(fields, cmd=cmd)) + "\n").encode())
                p.stdin.flush()
            return True
        except (OSError, ValueError):
            return False

    def on_line(self, line: str):
        try:
            e = json.loads(line)
            event = e["event"]
        except (ValueError, TypeError, KeyError):
            self.log(line)
            return
        if event == "status":
            status, error = e.get("status", ""), e.get("error", "")
            self.ready = status == "connected"
            if status == "failed":
                self.failure = error or "failed"
            self.log(f"Lantern: {status} {error}".rstrip())
        elif event == "proxy":
            self.log(f"Lantern: local proxy on port {e.get('port')}")
        elif event == "locations":
            if e.get("servers"):
                self.locations = e["servers"]
        elif event == "server":
            self.server = {k: e.get(k, "") for k in ("tag", "auto", "country_code", "city")}
            self.log(f"Lantern: server {self.server['country_code']} {self.server['city']}".rstrip())
        elif event == "datacap":
            self.quota = e
            self.log("Lantern: " + line)     # as received: "no cap sent" differs from a failed request
        elif event == "error":
            self.log(f"Lantern: {e.get('error', '')}")
        else:
            self.log(line)

    def _pump(self, proc):
        try:
            for raw in iter(proc.stdout.readline, b""):
                if proc is not self.proc:
                    break
                self.on_line(raw.decode("utf-8", "replace").rstrip("\r\n"))
        except Exception:
            pass
        if proc is self.proc:
            self.ready = False

    def stop(self):
        """Linux: SIGTERM, so lancore closes its tunnel. Windows has no such signal: the process is ended.
        lancore starts no other programs."""
        p, self.proc = self.proc, None
        self.ready = False
        if p is None:
            return
        try:
            if p.poll() is None:
                if os.name != "nt":
                    p.terminate()
                    try:
                        p.wait(STOP_WAIT)
                    except subprocess.TimeoutExpired:
                        p.kill()
                else:
                    p.kill()
                p.wait(2)
        except Exception:
            pass
        try:
            p.stdin.close()
        except Exception:
            pass
