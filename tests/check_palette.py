#!/usr/bin/python3
"""Change one Plasma wallpaper and verify the live palette, then restore it."""
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gi.repository import Gio, GLib
from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickItem
from panel import APP_ID, Panel

DEST = "org.kde.plasmashell"
PATH = "/PlasmaShell"
IFACE = "org.kde.PlasmaShell"


def main(alternate, screen):
    os.environ["QT_QPA_PLATFORM"] = "wayland"
    os.environ["QT_WAYLAND_SHELL_INTEGRATION"] = "layer-shell"
    app = QGuiApplication([])
    app.setDesktopFileName(APP_ID)
    app.setQuitOnLastWindowClosed(False)
    panel = Panel(app)

    def call(method, signature, args):
        return panel.bus.call_sync(DEST, PATH, IFACE, method, GLib.Variant(signature, args),
                                   None, Gio.DBusCallFlags.NONE, 3000, None).unpack()

    info, = call("wallpaper", "(u)", (screen,))
    original = info.get("Image")
    plugin = info.get("wallpaperPlugin")
    if plugin != "org.kde.image" or not original or original == alternate:
        raise SystemExit("Bu test farklı bir statik duvar kâğıdı gerektirir.")

    search = panel.window.findChild(QQuickItem, "emojiSearch")
    before = search.property("selectionColor").name()
    observed = None
    status = 1

    def change(image):
        call("setWallpaper", "(sa{sv}u)", (plugin, {"Image": GLib.Variant("s", image)}, screen))

    def changed():
        nonlocal observed, status
        accent = search.property("selectionColor").name()
        if not observed and accent != before:
            observed = accent
            print(f"Panel vurgu rengi {before} → {observed}", flush=True)
            QTimer.singleShot(500, lambda: change(original))
        elif observed and accent == before:
            status = 0
            print(f"Önceki duvar kâğıdı ve panel vurgu rengi geri geldi: {before}", flush=True)
            app.exit(0)

    sample = QTimer()
    sample.timeout.connect(changed)
    sample.start(100)
    try:
        QTimer.singleShot(100, lambda: change(alternate))
        QTimer.singleShot(25000, lambda: app.exit(1))
        app.exec()
    finally:
        current, = call("wallpaper", "(u)", (screen,))
        if current.get("Image") == alternate:
            change(original)
        restored, = call("wallpaper", "(u)", (screen,))
        assert restored.get("Image") == original
    return status


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]).resolve(strict=True).as_uri(), int(sys.argv[2]) if len(sys.argv) > 2 else 0))
