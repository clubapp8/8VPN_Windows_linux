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
