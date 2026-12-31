"""Lantern: command line, events, settings of the route, and the controller with a fake lancore."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
tmp = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = os.environ["XDG_DATA_HOME"] = os.environ["LOCALAPPDATA"] = tmp
import core, engine_lantern as el

assert el.core_args("d", 1819) == ["connect", "-data-dir", "d", "-port", "1819", "-routing", "full"]
a = el.core_args("d", 1, "tag1", True, True, True, "Asia/Tehran")
assert a[a.index("-routing") + 1] == "smart" and a[-2:] == ["-server", "tag1"]
assert "-ad-block" in a and "-skip-direct" in a and a[a.index("-timezone") + 1] == "Asia/Tehran"
assert el.clean_server("auto") == "" and el.clean_server("-x") == "" and el.clean_server(" t ") == "t"

lines = []
c = el.LanternCore("x", tmp, lines.append)
c.on_line('{"event":"status","status":"connected"}')
assert c.ready
c.on_line('{"event":"status","status":"failed","error":"no server"}')
assert not c.ready and c.failure == "no server"
c.on_line('{"event":"server","tag":"t","auto":true,"country_code":"DE","city":"B"}')
c.on_line('{"event":"datacap","enabled":true,"bytes_left":5}')
c.on_line('{"event":"locations","servers":[{"tag":"t"}]}')
assert c.server["country_code"] == "DE" and c.quota["bytes_left"] == 5 and c.locations == [{"tag": "t"}]
c.on_line("panic: x")
assert lines[-1] == "panic: x" and not c.send("locations")

def snap(**kw):
    return core.Snapshot(dict(core.DEFAULTS, **kw))

s = snap(route="lantern", socks_share=True, http_share=True, mode="proxy", system_proxy=True)
assert core.socks_bind(s) == "127.0.0.1" and not core.http_on(s) and core.exit_port(s) == s.socks_port
assert [r[0] for r in core.share_entries(s)] == ["socks", "http"]
assert "lancore" + core.EXE in core.CORE_PROCS and "lancore" + core.EXE in core.HELPER_PROCS
assert "lancore" + core.EXE in core.singbox_config(s)["route"]["rules"][1]["process_name"]

# controller + fake lancore (a script that can be executed directly, so not on Windows)
if os.name != "nt":
    fake = os.path.join(tmp, "lancore")
    with open(fake, "w") as f:
        f.write(f"""#!{sys.executable}
import json, os, signal, socket, sys, time
a = sys.argv
d, port = a[a.index("-data-dir") + 1], int(a[a.index("-port") + 1])
if "-server" in a:
    print(json.dumps(dict(event="status", status="failed", error="gone")), flush=True); sys.exit(1)
l = socket.socket(); l.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); l.bind(("127.0.0.1", port)); l.listen(8)
signal.signal(signal.SIGTERM, lambda *x: (open(os.path.join(d, "term"), "w").close(), sys.exit(0)))
print(json.dumps(dict(event="status", status="connected")), flush=True)
for line in sys.stdin:
    open(os.path.join(d, "cmd"), "w").write(line)
time.sleep(30)
""")
    os.chmod(fake, 0o755)
    core.LANCORE_EXE = fake
    ctl = core.Controller()
    s = core.Eff(snap(route="lantern", mode="proxy", system_proxy=False, socks_port=18196, free_ports=False,
                      lantern_server="old"))
    assert ctl._bring_up(s, False) and ctl._lantern.ready and ctl._core_dead(s) == ""
    assert any("trying automatic" in x for x in ctl.logs) and s.lantern_server == "old"
    assert ctl._lantern.send("select", tag="auto")
    for _ in range(50):
        if os.path.exists(os.path.join(core.lantern_dir(), "cmd")):
            break
        ctl._sleep(0.1)
    ctl._teardown()
    assert ctl._lantern is None and os.path.exists(os.path.join(core.lantern_dir(), "term"))
    assert os.path.exists(os.path.join(core.lantern_dir(), "cmd"))
    assert ctl._core_dead(s) == "r_core"

    core.LANCORE_EXE = os.path.join(tmp, "nothing")
    try:
        ctl._bring_up(s, False)
        raise AssertionError("no error")
    except core.Fatal as e:
        assert "lantern_err_missing" in str(e)
print("OK")
