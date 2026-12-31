"""OpenRung: command line, events, settings per route, and the controller with a fake orcore."""
import os, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
tmp = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = os.environ["XDG_DATA_HOME"] = os.environ["LOCALAPPDATA"] = tmp
import core, engine_openrung as eo

a = eo.core_args("d", "sb", 1819)
assert a == ["connect", "-data-dir", "d", "-sing-box", "sb", "-port", "1819"]
assert eo.core_args("d", "sb", 1, "127.0.0.1:1823", True)[-3:] == ["-upstream", "127.0.0.1:1823", "-prefer-ipv4"]

lines = []
c = eo.OpenRungCore("x", "y", tmp, lines.append)
c.on_line('{"event":"status","status":"connected","relay":"DE 1"}')
assert c.ready and lines[-1] == "OpenRung: connected DE 1"
c.on_line('{"event":"status","status":"connecting"}')
assert not c.ready
c.on_line("orcore: boom")
assert lines[-1] == "orcore: boom"
assert eo.log_line("+0000 INFO inbound/mixed[in]: connection") == "" and eo.log_line("ERROR x") == "ERROR x"
open(os.path.join(tmp, "singbox-1.json"), "w").close()
eo.clean_configs(tmp)
assert not os.path.exists(os.path.join(tmp, "singbox-1.json"))

def snap(**kw):
    return core.Snapshot(dict(core.DEFAULTS, **kw))

for route in ("openrung", "aether_openrung"):
    s = snap(route=route, socks_share=True, http_share=True, mode="proxy", system_proxy=True)
    assert core.socks_bind(s) == "127.0.0.1" and not core.http_on(s) and core.exit_port(s) == s.socks_port
    assert [r[0] for r in core.share_entries(s)] == ["socks", "http"]
    assert core.singbox_config(s)["dns"]["servers"][0]["type"] == "https"
assert core.inner_ports(snap(route="aether_openrung")) == {core.AETHER_FX_PORT}
assert core.inner_ports(snap(route="openrung")) == set()
assert "orcore" + core.EXE in core.CORE_PROCS and "orcore" + core.EXE in core.HELPER_PROCS

# controller + fake orcore (needs a script that can be executed directly, so not on Windows)
if os.name != "nt":
    fake = os.path.join(tmp, "orcore")
    with open(fake, "w") as f:
        f.write(f"""#!{sys.executable}
import json, os, signal, socket, sys, time
a = sys.argv
d, port = a[a.index("-data-dir") + 1], int(a[a.index("-port") + 1])
open(os.path.join(d, "singbox-fake.json"), "w").close()
l = socket.socket(); l.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); l.bind(("127.0.0.1", port)); l.listen(8)
signal.signal(signal.SIGTERM, lambda *x: (open(os.path.join(d, "term"), "w").close(), sys.exit(0)))
print(json.dumps(dict(event="status", status="connected", relay="fake")), flush=True)
time.sleep(30)
""")
    os.chmod(fake, 0o755)
    sb = os.path.join(tmp, "sing-box")
    open(sb, "w").close()
    core.ORCORE_EXE, core.SINGBOX_EXE = fake, sb
    data = os.path.join(core.DATA_DIR, "openrung")
    ctl = core.Controller()
    s = core.Eff(snap(route="openrung", mode="proxy", system_proxy=False, socks_port=18199, free_ports=False))
    assert ctl._bring_up(s, False) and ctl._or.ready and ctl._core_dead(s) == ""
    ctl._teardown()
    assert ctl._or is None and os.path.exists(os.path.join(data, "term"))
    assert not os.path.exists(os.path.join(data, "singbox-fake.json"))
    assert ctl._core_dead(s) == "r_core"

    # aether_openrung: Aether (faked) first, then orcore with it as upstream
    calls = []
    class Alive:
        def poll(self): return None
    def fake_aether(inner, fresh):
        calls.append((inner.route, inner.socks_port))
        ctl._aether = Alive()
        return True
    ctl._launch_aether = fake_aether
    s = core.Eff(snap(route="aether_openrung", mode="proxy", system_proxy=False, socks_port=18198))
    assert ctl._launch_core(s, False) and calls == [("aether", core.AETHER_FX_PORT)]
    assert any("-upstream 127.0.0.1:%d" % core.AETHER_FX_PORT in x for x in ctl.logs)
    ctl._stop_or()
    ctl._aether = None
print("OK")
