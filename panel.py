#!/usr/bin/python3
from collections import deque
import ctypes
from dataclasses import dataclass
import os
import sys
from uuid import uuid4

from gi.repository import Gio, GLib
from PySide6.QtCore import QEvent, QObject, Property, QSettings, Qt, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication, QIcon, QRegion
from PySide6.QtQml import QQmlApplicationEngine
import shiboken6

from clipboard import Clipboard
from data_model import Catalogue, GROUPS, ICONS, ROOT
from portal import KeyboardPortal

APP_ID = "io.github.local.EmojiPanel"
APP_NAME = "pgm emoji picker"
PATH = "/io/github/local/EmojiPanel"
SESSION = Gio.DBusCallFlags.NONE
DBUS_XML = f"""<node><interface name="{APP_ID}">
<method name="Open"><arg type="s" direction="in"/><arg type="s" direction="in"/>
<arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="b" direction="in"/>
<arg type="b" direction="in"/><arg type="u" direction="out"/><arg type="s" direction="out"/></method>
<method name="Dismiss"><arg type="s" direction="in"/></method>
<method name="Keyboard"><arg type="s" direction="in"/></method>
<method name="PendingFocus"><arg type="s" direction="in"/><arg type="s" direction="out"/></method>
<method name="FocusReady"><arg type="s" direction="in"/><arg type="s" direction="in"/>
<arg type="b" direction="in"/></method>
<method name="Authorize"/>
<method name="Stop"/>
</interface></node>"""


@dataclass
class PasteTransfer:
    source: int
    saved: dict
    token: str
    started: bool = False
    sent: bool = False
    delivered: bool = False
    settling: bool = False


def blur(window, region):
    """Call the installed KF6 KWindowEffects API on the PySide-managed QWindow."""
    try:
        library = ctypes.CDLL("libKF6WindowSystem.so.6")
        enable = library._ZN14KWindowEffects16enableBlurBehindEP7QWindowbRK7QRegion
    except (OSError, AttributeError):
        return
    enable.restype = None
    enable.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_void_p]
    enable(shiboken6.getCppPointer(window)[0], not region.isEmpty(), shiboken6.getCppPointer(region)[0])


class Panel(QObject):
    opening = Signal(int)
    closing = Signal()
    statusChanged = Signal()
    authorizationChanged = Signal()
    keyboardModeChanged = Signal()
    recentsChanged = Signal()

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.settings = QSettings("EmojiPanel", "EmojiPanel")
        self.catalogue = Catalogue(self.settings)
        self.token = None
        self.target = False
        self.class_name = ""
        self.desktop_name = ""
        self.choice = ""
        self.queued = deque()
        self.transfer = None
        self.finishing = False
        self.stopping = False
        self.keyboard_mode = False
        self.focus_request = None
        self.message = ""
        self.clipboard = Clipboard()
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        self.portal = KeyboardPortal(self.bus, self.settings, self.authorizationChanged.emit)
        self.kwin = None
        self.bus.signal_subscribe("org.freedesktop.DBus", "org.freedesktop.DBus", "NameOwnerChanged",
                                  "/org/freedesktop/DBus", "org.kde.KWin", SESSION, self.kwin_changed)
        reply = self.bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus",
                                   "org.freedesktop.DBus", "GetNameOwner",
                                   GLib.Variant("(s)", ("org.kde.KWin",)), None, SESSION, 2000, None)
        self.kwin = reply.unpack()[0]
        self.interface = Gio.DBusNodeInfo.new_for_xml(DBUS_XML)
        self.bus.register_object(PATH, self.interface.interfaces[0], self.dispatch, None, None)
        result = self.bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus",
                                    "org.freedesktop.DBus", "RequestName",
                                    GLib.Variant("(su)", (APP_ID, 4)), None, SESSION, 2000, None)
        if result.unpack()[0] != 1:
            raise RuntimeError(f"{APP_NAME} zaten çalışıyor.")

        engine = QQmlApplicationEngine(self)
        engine.rootContext().setContextProperty("panel", self)
        engine.rootContext().setContextProperty("appName", APP_NAME)
        engine.rootContext().setContextProperty("emojiModel", self.catalogue)
        engine.rootContext().setContextProperty("categoryLabels", list(GROUPS))
        engine.rootContext().setContextProperty("categoryIcons", list(ICONS))
        engine.load(QUrl.fromLocalFile(str(ROOT / "qml/Panel.qml")))
        if not engine.rootObjects():
            raise RuntimeError("QML paneli yüklenemedi.")
        self.window = engine.rootObjects()[0]
        self.window.installEventFilter(self)
        app.aboutToQuit.connect(engine.deleteLater)
        self.restore_timer = QTimer(self)
        self.restore_timer.setSingleShot(True)
        self.restore_timer.timeout.connect(self.restore_clipboard)
        self.focus_timer = QTimer(self)
        self.focus_timer.setSingleShot(True)
        self.focus_timer.timeout.connect(self.focus_timeout)
        if self.settings.value("portalRestoreToken", "", str):
            QTimer.singleShot(0, self.portal.authorize)

    def kwin_changed(self, _bus, _sender, _path, _iface, _signal, args):
        self.kwin = args.unpack()[2]
        if self.token:
            self.finish()

    def eventFilter(self, watched, event):
        if (event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape
                and self.token and self.window.isActive()):
            self.cancel()
            return True
        return False

    def dispatch(self, _bus, sender, _path, _iface, method, args, invocation):
        if method not in ("Authorize", "Stop") and sender != self.kwin:
            invocation.return_dbus_error(APP_ID + ".AccessDenied", "This method is reserved for KWin.")
            return
        values = args.unpack()
        if self.stopping and method == "Stop":
            invocation.return_value(None)
            return
        if self.stopping:
            invocation.return_dbus_error(APP_ID + ".Stopping", "The panel is stopping.")
            return
        if method == "Open":
            invocation.return_value(GLib.Variant("(us)", (os.getpid(), self.bus.get_unique_name())))
            self.open(*values)
            return
        if method == "PendingFocus":
            request = self.focus_request if values[0] == self.token else None
            invocation.return_value(GLib.Variant("(s)", (request or "",)))
            return
        invocation.return_value(None)
        if method == "Dismiss" and values[0] == self.token:
            self.cancel()
        elif method == "Keyboard" and values[0] == self.token:
            self.enable_keyboard()
        elif method == "FocusReady":
            token, request, ok = values
            if token == self.token and request == self.focus_request:
                self.focus_ready(ok)
        elif method == "Authorize":
            self.authorize()
        elif method == "Stop":
            self.stopping = True
            self.finish()
            self.restore_clipboard()
            QTimer.singleShot(300, lambda: self.app.exit(0))

    def open(self, token, class_name, desktop_name, screen_name, target, keyboard):
        if self.token:
            self.finish()
        self.token, self.target = token, target
        self.class_name, self.desktop_name = class_name.casefold(), desktop_name.casefold()
        self.set_message("")
        screen = next((screen for screen in self.app.screens() if screen.name() == screen_name),
                      self.app.primaryScreen())
        self.window.setScreen(screen)
        self.set_keyboard_mode(keyboard)
        self.window.show()
        self.update_window_frame()
        self.opening.emit(0 if self.catalogue.recent else 1)

    @Property(bool, notify=keyboardModeChanged)
    def keyboardMode(self):
        return self.keyboard_mode

    def set_keyboard_mode(self, enabled):
        if self.keyboard_mode != enabled:
            self.keyboard_mode = enabled
            self.keyboardModeChanged.emit()
            self.window.update()

    @Slot()
    def update_window_frame(self):
        if not getattr(self, "window", None) or not self.window.isVisible():
            return
        mask = self.window.property("frameMask")
        if isinstance(mask, QRegion):
            self.window.setMask(mask)
            blur(self.window, mask)

    @Slot()
    def enable_keyboard(self):
        if (self.token and not self.finishing and not self.choice and not self.focus_request
                and (not self.transfer or self.transfer.sent)):
            self.set_keyboard_mode(True)
            self.window.requestActivate()

    def focus_timeout(self):
        if self.focus_request:
            self.focus_ready(False)

    @Property(bool, notify=authorizationChanged)
    def authorized(self):
        return self.portal.ready

    @Property(bool, notify=authorizationChanged)
    def authorizing(self):
        return self.portal.opening

    @Property(str, notify=authorizationChanged)
    def authorizationError(self):
        return self.portal.error

    @Property(str, notify=statusChanged)
    def status(self):
        return self.message

    def set_message(self, message):
        self.message = message
        self.statusChanged.emit()

    @Slot(str, int, int, int, bool)
    def filter(self, query, group, tone, hair=0, show_variants=False):
        self.catalogue.filter(query, group, tone, hair, show_variants)

    @Slot(int)
    def choose(self, index):
        if not self.token or self.finishing:
            return
        if not self.portal.ready:
            self.set_message("Otomatik ekleme için önce KDE klavye iznini verin.")
            return
        if not self.target:
            self.set_message("Önce hedef uygulamada yazı alanına odaklanın, ardından Meta + . tuşlarına basın.")
            return
        glyph = self.catalogue.glyph_at(index)
        if glyph:
            self.queued.append(glyph)
            self.start_next_choice()

    def start_next_choice(self):
        if not self.token or self.finishing or self.choice:
            return
        if self.transfer:
            if self.transfer.sent and self.transfer.delivered and not self.transfer.settling:
                if self.queued:
                    self.restore_clipboard(reuse=True)
                elif not self.keyboard_mode:
                    self.enable_keyboard()
            return
        if not self.queued:
            return
        self.set_message("")
        self.choice = self.queued.popleft()
        token = self.token
        self.clipboard.snapshot(lambda snapshot: self.snapshot_ready(token, snapshot))

    def snapshot_ready(self, token, snapshot):
        if self.token != token or not self.choice or self.finishing:
            return
        if snapshot is None:
            self.choice = ""
            self.queued.clear()
            self.set_message("Pano güvenli biçimde okunamadı. Mevcut içerik korundu.")
            return
        generation, saved = snapshot
        if self.clipboard.generation != generation:
            self.choice = ""
            self.queued.clear()
            self.set_message("Pano değiştiği için emoji eklenmedi.")
            return
        self.paste(saved)

    @Slot()
    def cancel(self):
        if self.token and not self.finishing:
            self.finishing = True
            self.choice = ""
            self.queued.clear()
            if self.focus_request:
                self.focus_request = None
                self.focus_timer.stop()
                self.restore_clipboard()
            if self.target and self.window.isActive():
                self.request_target_focus(closing=True)
            self.closing.emit()

    @Slot()
    def authorize(self):
        if self.token:
            self.cancel()
        self.portal.authorize()

    @Slot()
    def animation_finished(self):
        if self.token and self.finishing:
            self.finish()

    def finish(self):
        if self.focus_request:
            self.restore_clipboard()
        self.focus_timer.stop()
        self.focus_request = None
        self.token = None
        self.finishing = False
        self.choice = ""
        self.queued.clear()
        self.set_keyboard_mode(False)
        self.window.hide()

    def paste(self, saved):
        data = self.choice.encode()
        formats = {b"text/plain;charset=utf-8": data, b"text/plain": data,
                   Clipboard.SECRET: b"secret", Clipboard.MARKER: b"1"}
        source = self.clipboard.publish(formats, self.clipboard_delivered)
        if not source:
            self.choice = ""
            self.queued.clear()
            self.set_message("Pano erişimi kayboldu. Emoji eklenmedi.")
            return
        transfer = self.transfer = PasteTransfer(source, saved, self.token)

        def prepared():
            if self.transfer is not transfer or transfer.settling:
                return
            if not self.choice or not self.clipboard.available or source not in self.clipboard.sources:
                self.choice = ""
                self.queued.clear()
                self.restore_clipboard()
                return
            self.request_target_focus()

        self.clipboard.synchronize(prepared)
        self.restore_timer.start(3000)

    def request_target_focus(self, closing=False):
        prefix = "close:" if closing else ""
        self.focus_request = prefix + uuid4().hex
        self.focus_timer.start(1000)
        self.bus.call("org.kde.kglobalaccel", "/component/kwin", "org.kde.kglobalaccel.Component",
                      "invokeShortcut", GLib.Variant("(s)", ("Local Emoji Panel Focus",)),
                      None, SESSION, 1000, None, None, None)

    def focus_ready(self, ok):
        self.focus_timer.stop()
        self.focus_request = None
        if self.finishing:
            return
        transfer = self.transfer
        glyph, self.choice = self.choice, ""
        if not ok or not transfer or not glyph:
            self.queued.clear()
            self.restore_clipboard()
            self.set_message("Yazı alanının penceresi doğrulanamadı. Emoji eklenmedi.")
            return
        self.set_keyboard_mode(False)
        if not self.clipboard.available or transfer.source not in self.clipboard.sources:
            self.queued.clear()
            self.restore_clipboard()
            self.set_message("Pano değiştiği için emoji eklenmedi.")
            return
        terminal = any(name in self.class_name or name in self.desktop_name
                       for name in ("konsole", "yakuake", "kitty", "alacritty", "foot", "wezterm",
                                    "org.gnome.terminal", "org.gnome.console", "com.raggesilver.blackbox"))

        def still_targeted():
            return (self.token == transfer.token and not self.finishing and self.transfer is transfer
                    and not transfer.settling and self.clipboard.available
                    and transfer.source in self.clipboard.sources)

        def paste_started():
            transfer.started = True

        self.portal.paste(terminal, still_targeted, paste_started, lambda sent: self.paste_sent(transfer, glyph, sent))

    def clipboard_delivered(self, source, mime):
        transfer = self.transfer
        if (transfer and transfer.source == source and transfer.started
                and mime in (b"text/plain;charset=utf-8", b"text/plain")):
            transfer.delivered = True
            self.start_next_choice()

    def paste_sent(self, transfer, glyph, ok):
        if self.transfer is not transfer or transfer.settling:
            return
        if ok:
            transfer.sent = True
            self.restore_timer.start(850)
            if self.catalogue.remember(glyph):
                self.recentsChanged.emit()
            self.start_next_choice()
        else:
            self.queued.clear()
            self.restore_clipboard()
            self.set_message("KDE klavye oturumu emoji ekleyemedi.")

    def restore_clipboard(self, reuse=False):
        transfer = self.transfer
        if transfer is None or transfer.settling:
            return
        transfer.settling = True
        self.restore_timer.stop()
        if self.choice:
            self.choice = ""
            self.queued.clear()
            self.focus_request = None
            self.focus_timer.stop()

        def restore():
            if self.transfer is not transfer:
                return
            if not self.clipboard.available or transfer.source not in self.clipboard.sources:
                self.transfer = None
                if self.queued:
                    self.set_message("Pano değiştiği için sıradaki emojiler eklenmedi.")
                self.queued.clear()
                return
            if reuse and self.token == transfer.token and not self.finishing and self.queued:
                # The previous paste read its payload. Keep the original clipboard snapshot for the burst.
                self.choice = self.queued.popleft()
                self.paste(transfer.saved)
                return
            # A compositor hint on Klipper's ownership offer is not an original payload.
            transfer.saved.pop(b"application/x-kde-onlyReplaceEmpty", None)
            self.clipboard.publish(transfer.saved)

            def restored():
                self.transfer = None
                self.start_next_choice()
                if not self.keyboard_mode and not self.queued:
                    self.enable_keyboard()

            self.clipboard.synchronize(restored)

        if self.clipboard.available:
            self.clipboard.synchronize(restore)
        else:
            restore()


def main():
    os.environ.setdefault("QT_QPA_PLATFORM", "wayland")
    os.environ["QT_WAYLAND_SHELL_INTEGRATION"] = "layer-shell"
    app = QGuiApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("EmojiPanel")
    app.setDesktopFileName(APP_ID)
    app.setWindowIcon(QIcon.fromTheme("face-smile"))
    app.setQuitOnLastWindowClosed(False)
    panel = Panel(app)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
