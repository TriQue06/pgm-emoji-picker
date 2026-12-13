"""Keyboard-only xdg-desktop-portal session. No screen or pointer access."""
from uuid import uuid4

from gi.repository import Gio, GLib
from PySide6.QtCore import QTimer

DEST = "org.freedesktop.portal.Desktop"
PATH = "/org/freedesktop/portal/desktop"
REMOTE = DEST.rsplit(".", 1)[0] + ".RemoteDesktop"
REQUEST = "org.freedesktop.portal.Request"
SESSION = "org.freedesktop.portal.Session"
V = GLib.Variant


class KeyboardPortal:
    def __init__(self, bus, settings, changed):
        self.bus = bus
        self.settings = settings
        self.changed = changed
        self.handle = None
        self.opening = False
        self.ready = False
        self.error = ""
        self.request = None
        self.closed_subscription = 0

    def call(self, method, signature, args, callback, path=PATH, interface=REMOTE):
        def done(bus, result):
            try:
                reply = bus.call_finish(result)
            except GLib.Error as error:
                callback(None, error)
            else:
                callback(reply.unpack(), None)
        self.bus.call(DEST, path, interface, method, V(signature, args), None,
                      Gio.DBusCallFlags.NONE, 5000, None, done)

    def send_request(self, method, signature, args, options, continuation):
        token = "emoji_" + uuid4().hex
        sender = self.bus.get_unique_name()[1:].replace(".", "_")
        expected = f"{PATH}/request/{sender}/{token}"
        options["handle_token"] = V("s", token)

        def response(_bus, _sender, _path, _iface, _signal, parameters):
            self.clear_request()
            code, results = parameters.unpack()
            if code == 0:
                continuation(results)
            else:
                self.failed("KDE klavye izni verilmedi veya oturum iptal edildi.")

        ident = self.bus.signal_subscribe(DEST, REQUEST, "Response", expected, None,
                                          Gio.DBusSignalFlags.NONE, response)
        self.request = (expected, ident)

        def acknowledged(reply, error):
            if self.request != (expected, ident):
                return
            if error or reply[0] != expected:
                self.failed("KDE klavye portalına erişilemedi.")
        self.call(method, signature, (*args, options), acknowledged)

    def clear_request(self):
        if self.request:
            self.bus.signal_unsubscribe(self.request[1])
            self.request = None

    def authorize(self):
        if self.opening or self.ready:
            return
        self.opening = True
        self.error = ""
        self.changed()
        self.send_request("CreateSession", "(a{sv})", (),
                          {"session_handle_token": V("s", "emoji_" + uuid4().hex)},
                          self.select_devices)

    def select_devices(self, results):
        self.handle = results.get("session_handle")
        if not self.handle:
            self.failed("KDE klavye oturumu oluşturulamadı.")
            return
        self.closed_subscription = self.bus.signal_subscribe(
            DEST, SESSION, "Closed", self.handle, None, Gio.DBusSignalFlags.NONE,
            lambda *_: self.failed("KDE klavye oturumu kapandı. Yeniden izin verin."))
        options = {"types": V("u", 1), "persist_mode": V("u", 2)}
        if token := self.settings.value("portalRestoreToken", "", str):
            options["restore_token"] = V("s", token)
        self.send_request("SelectDevices", "(oa{sv})", (self.handle,), options,
                          lambda _: self.send_request("Start", "(osa{sv})",
                                                      (self.handle, ""), {}, self.started))

    def started(self, results):
        if not results.get("devices", 0) & 1:
            self.failed("Klavye erişimi verilmedi.")
            return
        self.settings.setValue("portalRestoreToken", results.get("restore_token", ""))
        self.settings.sync()
        self.opening, self.ready = False, True
        self.changed()

    def failed(self, reason):
        request = self.request
        self.clear_request()
        if request:
            self.call("Close", "()", (), lambda *_: None, request[0], REQUEST)
        if self.closed_subscription:
            self.bus.signal_unsubscribe(self.closed_subscription)
            self.closed_subscription = 0
        if handle := self.handle:
            self.call("Close", "()", (), lambda *_: None, handle, SESSION)
        self.handle = None
        self.opening = self.ready = False
        self.error = reason
        self.changed()

    def paste(self, terminal, still_targeted, paste_started, completed):
        if not self.ready:
            completed(False)
            return
        # XKB keysyms resolved by KDE against the active keyboard layout.
        control, shift, v = 0xffe3, 0xffe1, 0x76
        modifiers = (control, shift) if terminal else (control,)
        handle = self.handle
        chord = [(key, 1) for key in modifiers] + [(v, 1), (v, 0)]
        chord.extend((key, 0) for key in reversed(modifiers))
        failed = False
        pressed = set()

        def advance():
            nonlocal failed
            if not chord:
                completed(not failed)
                return
            keysym, state = chord.pop(0)
            if state:
                if failed or not still_targeted():
                    failed = True
                    advance()
                    return
                pressed.add(keysym)
            elif keysym not in pressed:
                advance()
                return
            else:
                pressed.remove(keysym)

            def sent(_reply, error):
                nonlocal failed
                failed |= error is not None
                # Give the compositor and client time to apply modifier changes.
                QTimer.singleShot(16, advance)

            if keysym == v and state:
                paste_started()
            self.call("NotifyKeyboardKeysym", "(oa{sv}iu)", (handle, {}, keysym, state), sent)

        advance()
