"""Lantern interface (port of LanternLocationUi.kt and LanternSettingsUi.kt): server picker, routing mode,
data bar and Settings -> Lantern. Depends only on core, engine_lantern, ui_kit, fx_locations_ui and ui_openrung."""
import threading

from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QProgressBar, QVBoxLayout, QWidget

import core
import engine_lantern
from core import S
from fx_locations_ui import dialog_button, scrolling
from ui_kit import L, Btn, Chips, Sheet, SwitchRow, pal
from ui_openrung import Row, country_name


def _label(text, name="hint"):
    lab = QLabel(text)
    lab.setObjectName(name)
    lab.setWordWrap(True)
    return lab


def button_text(in_use=None):
    """(country code, text) of the location button: what is really in use while connected, else the choice."""
    if in_use:
        auto, cc, city = bool(in_use.get("auto")), in_use.get("country_code", "").upper(), in_use.get("city", "")
    else:
        auto = not S.lantern_server
        cc, city = ("", "") if auto else (S.lantern_server_cc, S.lantern_server_city)
    place = " · ".join(x for x in (country_name(cc) if cc else "", city) if x)
    if auto:
        return cc, " · ".join(x for x in (L("region_auto"), place) if x)
    return cc, place or S.lantern_server


def choose(put, ctl, item):
    """item None = automatic. Saves the choice and applies it to a running connection."""
    item = item or {"tag": "", "country_code": "", "city": ""}
    put(lantern_server=item["tag"], lantern_server_cc=item["country_code"], lantern_server_city=item["city"])
    ctl.select_lantern(item["tag"])


def location_fields(add, win, put, enabled=True):
    add(_label(L("lantern_location"), "sub"))
    cc, text = button_text(win.ctl.lantern_server_in_use())
    row = Row(text, cc, lambda: LocationSheet(win, win.ctl, lambda item: choose(put, win.ctl, item)).exec(),
              variant="row", chevron=True)
    row.setEnabled(enabled)
    add(row)


def routing_fields(add, put, enabled=True):
    add(_label(L("lantern_routing"), "sub"))
    add(Chips([(False, L("lantern_routing_full")), (True, L("lantern_routing_smart"))], S.lantern_smart,
              lambda x: put(lantern_smart=x), enabled))
    add(_label(L("lantern_routing_smart_hint" if S.lantern_smart else "lantern_routing_full_hint")))


def settings_panel(add, win, put):
    """Settings -> Lantern. Changes of routing and ad blocking apply from the next connection."""
    location_fields(add, win, put)
    routing_fields(add, put)
    if S.lantern_smart:   # only smart routing has direct rules
        add(SwitchRow(L("lantern_skip_direct"), S.lantern_skip_direct, lambda v: put(lantern_skip_direct=bool(v))))
        add(_label(L("lantern_skip_direct_hint")))
    add(SwitchRow(L("lantern_ad_block"), S.lantern_ad_block, lambda v: put(lantern_ad_block=bool(v))))
    add(_label(L("lantern_ad_block_hint")))
    b = Btn(L("lantern_reset"), "tonal", icon="settings")
    # the chosen server and the data allowance stay (LanternCore.resetSettings)
    b.clicked.connect(lambda *_: put(lantern_smart=False, lantern_ad_block=False, lantern_skip_direct=False))
    add(b)


class _Loader(QObject):
    done = pyqtSignal(bool)


class LocationSheet(Sheet):
    """Automatic, then the servers grouped by country."""

    def __init__(self, parent, ctl, on_pick):
        super().__init__(parent, L("lantern_location"), 400)
        self.ctl, self._pick = ctl, on_pick
        self.data_dir = core.lantern_dir()
        self.servers = engine_lantern.cached_locations(self.data_dir)
        self.busy = False
        self.search = QLineEdit()
        self.search.setPlaceholderText(L("search"))
        self.v.addWidget(self.search)
        self.status = _label("", "err")
        self.status.hide()
        self.v.addWidget(self.status)
        body = QWidget()
        self.bl = QVBoxLayout(body)
        self.bl.setContentsMargins(0, 0, 6, 0)
        self.bl.setSpacing(2)
        self.rows = []
        sc = scrolling(body)
        sc.setFixedHeight(340)
        self.v.addWidget(sc)
        self.search.textChanged.connect(lambda *_: self.render())
        h = QHBoxLayout()
        self.refresh_btn = dialog_button(L("or_refresh"), lambda *_: self.load())
        h.addWidget(self.refresh_btn)
        h.addStretch()
        h.addWidget(dialog_button(L("cancel"), self.reject))
        self.v.addLayout(h)
        self.loader = _Loader()
        self.loader.done.connect(self.loaded)
        self.render()
        if not self.servers:
            self.status.setText(L("lantern_list_empty"))
            self.status.show()
        # a running core is asked every time (no network request), otherwise only when there is no list
        if ctl.phase == "connected" or (ctl.phase == "idle" and not self.servers):
            self.load()

    def load(self):
        if self.busy or self.ctl.phase not in ("idle", "connected"):
            return
        self.busy = True
        self.refresh_btn.setEnabled(False)
        self.refresh_btn.setText(L("or_refreshing"))
        self.status.hide()
        loader, ctl = self.loader, self.ctl

        def work():
            try:
                ok = bool(ctl.refresh_lantern())
            except Exception:
                ok = False
            try:
                loader.done.emit(ok)
            except RuntimeError:     # sheet closed before the worker finished
                pass
        threading.Thread(target=work, daemon=True).start()

    def loaded(self, ok):
        self.busy = False
        self.refresh_btn.setEnabled(True)
        self.refresh_btn.setText(L("or_refresh"))
        self.servers = engine_lantern.cached_locations(self.data_dir)
        if not ok:
            self.status.setText(L("lantern_list_failed"))
            self.status.show()
        self.render()

    def pick(self, item):
        self._pick(item)
        self.accept()

    def _add(self, w):
        self.bl.addWidget(w)
        self.rows.append(w)

    def render(self):
        while self.bl.count():
            it = self.bl.takeAt(0)
            if it.widget():
                it.widget().hide()
                it.widget().deleteLater()
        self.rows = []
        q = self.search.text().strip().lower()
        self._add(Row(L("region_auto"), "", lambda: self.pick(None), not S.lantern_server))
        groups = {}
        for s in self.servers:
            groups.setdefault(s["country_code"], []).append(s)
        names = {cc: country_name(cc, items[0]["country"]) or "?" for cc, items in groups.items()}
        for cc in sorted(groups, key=names.get):
            items = groups[cc]
            if q and q not in names[cc].lower() and q not in cc.lower():
                items = [s for s in items if q in s["city"].lower()]
            if not items:
                continue
            self._add(_label(names[cc], "sub"))
            for s in items:
                self._add(Row(s["city"] or names[cc], cc, lambda i=s: self.pick(i),
                              s["tag"] == S.lantern_server, s["protocol"]))
        self.bl.addStretch()


def data_size(n: int) -> str:
    return f"{n / 1073741824:.2f} GB" if n >= 1073741824 else f"{max(n, 0) / 1048576:.0f} MB"


class UsageBar(QWidget):
    """The data allowance as one bar: used on the left, total on the right in every language. Shows the last
    known value while disconnected; hidden on other routes and when Lantern sends no cap."""

    def __init__(self):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 2, 20, 2)
        v.setSpacing(4)
        self.box = QWidget()
        self.box.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        b = QVBoxLayout(self.box)
        b.setContentsMargins(0, 0, 0, 0)
        b.setSpacing(4)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        b.addWidget(self.bar)
        h = QHBoxLayout()
        self.used, self.total = _label(""), _label("")
        h.addWidget(self.used)
        h.addStretch()
        h.addWidget(self.total)
        b.addLayout(h)
        v.addWidget(self.box)
        self.spent = _label(L("lantern_data_used_up"), "err")
        self.spent.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(self.spent)
        self.hide()
        self.timer = QTimer(self)      # the running core writes new values; an ended period disappears
        self.timer.timeout.connect(self.refresh)
        self.timer.start(3000)

    def refresh(self):
        q = engine_lantern.saved_quota(core.lantern_dir()) if core.uses_lantern(core.cfg()) else None
        if q is None:
            self.hide()
            return
        spent = q.get("exhausted") or q.get("bytes_left") == 0
        total, left = q.get("bytes_allotted"), q.get("bytes_left")
        used = total if spent else None if total is None or left is None else max(total - left, 0)
        show_bar = bool(total) and used is not None
        self.box.setVisible(show_bar)
        if show_bar:
            color = pal()["danger" if spent else "primary"]
            self.bar.setStyleSheet(f"QProgressBar {{ border: none; border-radius: 3px; background: {pal()['card2']}; }}"
                                   f"QProgressBar::chunk {{ border-radius: 3px; background: {color}; }}")
            self.bar.setValue(min(1000, int(used * 1000 / total)))
            self.used.setText(L("lantern_usage_used", v=data_size(used)))
            self.total.setText(L("lantern_usage_total", v=data_size(total)))
        self.spent.setText(L("lantern_data_used_up"))
        self.spent.setVisible(bool(spent))
        self.setVisible(show_bar or bool(spent))
