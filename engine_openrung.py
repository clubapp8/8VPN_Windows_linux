"""OpenRung: runs orcore, which runs its own sing-box (Android: OpenRungCore.kt).

orcore serves SOCKS5 and HTTP on one 127.0.0.1 port and prints one JSON event per line. No Qt in this module."""
import glob
import json
import os
import shutil
import socket
import subprocess
import sys
import threading

STOP_WAIT = 5.0      # orcore has to stop its sing-box first
CONNECT_LIMIT = 120  # seconds until "connected" (TunnelService.runOpenRung)


def has_ipv6() -> bool:
    """True when the PC has a route to the IPv6 internet. No packet is sent."""
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_DGRAM) as s:
            s.connect(("2606:4700:4700::1111", 443))
        return True
    except OSError:
        return False


def core_args(data_dir, singbox, port, upstream=None, prefer_ipv4=False):
    a = ["connect", "-data-dir", data_dir, "-sing-box", singbox, "-port", str(port)]
    if upstream:
        a += ["-upstream", upstream]
    if prefer_ipv4:
        a.append("-prefer-ipv4")
    return a


def clean_configs(data_dir):
    """A config left by a killed run holds relay credentials."""
    for path in glob.glob(os.path.join(glob.escape(data_dir), "singbox-*.json")):
        try:
            os.remove(path)
        except OSError:
            pass


def singbox_for(singbox, data_dir, log=print) -> str:
    """Linux: the app's sing-box may carry file capabilities (for the TUN). Such a process hides its program from
    the TUN's process rules, so its relay connection would loop back into the TUN. orcore gets a plain copy
    under the same name; other systems use the program itself."""
    if not sys.platform.startswith("linux"):
        return singbox
    try:
        os.getxattr(singbox, "security.capability")
    except (OSError, AttributeError):
        return singbox
    copy = os.path.join(data_dir, "sing-box")
    try:
        shutil.copyfile(singbox, copy)   # data only: the capabilities are not copied
        os.chmod(copy, 0o755)
    except OSError as e:
        log(f"OpenRung: could not copy sing-box ({e})")
        return singbox
    return copy


def log_line(line: str) -> str:
    """sing-box logs every connection at info level: only its warnings and errors are kept."""
    if " INFO " in line and ("inbound/" in line or "outbound/" in line or "connection" in line):
        return ""
    return line


class OpenRungCore:
    def __init__(self, exe, singbox, data_dir, log, env=None, creationflags=0):
        self.exe, self.singbox, self.data_dir, self.log = exe, singbox, data_dir, log
        self.env, self.creationflags = env, creationflags
        self.proc = None
        self.ready = False      # True while orcore reports "connected"

    @property
    def alive(self) -> bool:
        p = self.proc
        return p is not None and p.poll() is None

    def start(self, port, upstream=None, prefer_ipv4=False):
        os.makedirs(self.data_dir, exist_ok=True)
        clean_configs(self.data_dir)
        singbox = singbox_for(self.singbox, self.data_dir, self.log)
        args = core_args(self.data_dir, singbox, port, upstream, prefer_ipv4)
        self.log("exec: orcore " + " ".join(args))
        self.proc = subprocess.Popen([self.exe] + args, cwd=self.data_dir, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, env=self.env, creationflags=self.creationflags)
        threading.Thread(target=self._pump, args=(self.proc,), daemon=True).start()

    def on_line(self, line: str):
        try:
            e = json.loads(line)
            event = e["event"]
        except (ValueError, TypeError, KeyError):
            self.log(line)
            return
        if event == "status":
            status = e.get("status", "")
            self.ready = status == "connected"
            detail = " · ".join(x for x in (e.get("relay"), e.get("error")) if x)
            self.log(f"OpenRung: {status} {detail}".rstrip())
        elif event == "log":
            self.log(log_line(e.get("line", "")))
        elif event == "proxy":
            self.log(f"OpenRung: local proxy on port {e.get('port')}")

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
        """Linux: SIGTERM, so orcore stops sing-box itself. Windows has no such signal: ending orcore also ends
        its sing-box (orcore keeps it in a kill-on-close job)."""
        p, self.proc = self.proc, None
        self.ready = False
        if p is None:
            return
        kids = []
        try:
            import psutil
            kids = psutil.Process(p.pid).children(recursive=True)
        except Exception:
            pass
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
        for k in kids:
            try:
                k.kill()
            except Exception:
                pass
        clean_configs(self.data_dir)
