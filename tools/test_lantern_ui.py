"""Lantern interface (part 15a): location button and picker, routing, data bar, Settings. PyQt6 offscreen."""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
tmp = tempfile.mkdtemp()
os.environ["XDG_CONFIG_HOME"] = os.environ["XDG_DATA_HOME"] = os.environ["LOCALAPPDATA"] = os.environ["APPDATA"] = tmp
import core
core.DATA_DIR = tmp
core.SETTINGS_FILE = os.path.join(tmp, "settings.json")
core.LANCORE_EXE = os.path.join(tmp, "nothing")
import engine_lantern, main, ui_lantern
from PyQt6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])
S = core.S
data = core.lantern_dir()
engine_lantern.store_locations(data, [
    {"tag": "a", "protocol": "p", "country": "Germany", "country_code": "DE", "city": "Berlin"},
    {"tag": "b", "protocol": "p", "country": "Netherlands", "country_code": "NL", "city": "Amsterdam"}])
engine_lantern.store_quota(data, {"enabled": True, "bytes_left": 400 * 1048576, "bytes_allotted": 1000 * 1048576})

win = main.MainWindow(core.Controller())
S.set(route="lantern")
win.home.refresh()
bar = win.home.lantern_bar
bar.refresh()
assert not bar.isHidden() and "600 MB" in bar.used.text() and bar.bar.value() == 600 and bar.spent.isHidden()
engine_lantern.store_quota(data, {"exhausted": True})
bar.refresh()
assert bar.bar.value() == 1000 and not bar.spent.isHidden()
S.set(route="aether")
bar.refresh()
assert bar.isHidden()
S.set(route="lantern")


def put(**kw):
    S.set(**kw)


sheet = ui_lantern.LocationSheet(win, win.ctl, lambda item: ui_lantern.choose(put, win.ctl, item))
rows = lambda: [w.text_value for w in sheet.rows if isinstance(w, ui_lantern.Row)]
assert len(rows()) == 3
sheet.search.setText("amster")
assert len(rows()) == 2
next(w for w in sheet.rows if getattr(w, "text_value", "").startswith("Amsterdam")).click()
assert S.lantern_server == "b" and S.lantern_server_cc == "NL"
assert "Amsterdam" in ui_lantern.button_text()[1]
assert "Berlin" in ui_lantern.button_text({"auto": True, "country_code": "de", "city": "Berlin"})[1]
sheet.loaded(False)
assert not sheet.status.isHidden()
for lang in ("fa", "en"):
    S.set(language=lang, lantern_smart=True)
    win.settings.open_section("lantern")
    win.home.refresh()
print("OK")

# account card: sign in, device limit, signed in, sign out asks twice
import time
from PyQt6.QtWidgets import QLineEdit
from ui_kit import Btn, L
core.LANCORE_EXE = __file__                  # "available"; the commands themselves are replaced
S.set(language="en")
calls = []


def fake(command, creds=None):
    calls.append((command, creds))
    if command == "login" and "remove_device" not in creds:
        return True, "", [{"id": "1", "name": "Old PC"}]
    engine_lantern.store_account(data, command, {"logged_in": command != "logout", "email": "a@b.c", "pro": True})
    return True, "", []


win.ctl.lantern_account = fake
win.settings.open_section("lantern")
st = ui_lantern.account_of(win)


def press(key, **kw):
    text = L(key, **kw) if key else kw["text"]
    app.processEvents()
    next(b for b in win.settings.findChildren(Btn) if b.text().replace("&&", "&") == text and b.isEnabled()
         and not b.isHidden() and b.parent() is not None).click()
    for _ in range(100):
        app.processEvents()
        if not st.busy:
            break
        time.sleep(0.02)


st.email, st.password = "a@b.c", "pw"
press("lantern_sign_in")
assert st.devices and calls[-1][0] == "login"
press(None, text="Old PC")
press("lantern_device_remove", v="Old PC")
assert calls[-1][1]["remove_device"] == "1" and st.password == ""
assert engine_lantern.saved_account(data)["email"] == "a@b.c"
press("lantern_sign_out")
assert st.confirm_logout and calls[-1][0] == "login"
press("lantern_sign_out_confirm")
assert calls[-1][0] == "logout" and not engine_lantern.saved_account(data)["email"]
assert any(e.echoMode() == QLineEdit.EchoMode.Password for e in win.settings.findChildren(QLineEdit))
S.set(language="fa")
win.settings.build()
print("account UI OK")
