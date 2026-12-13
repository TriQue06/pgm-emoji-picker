# Standalone portal smoke test using the production session implementation.
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gi.repository import Gio, GLib
from PySide6.QtCore import QSettings
from portal import KeyboardPortal

loop = GLib.MainLoop()

def changed():
    print(f"opening={portal.opening}, ready={portal.ready}, error={portal.error}", flush=True)
    if portal.ready or portal.error:
        loop.quit()

portal = KeyboardPortal(Gio.bus_get_sync(Gio.BusType.SESSION), QSettings("EmojiPanel", "EmojiPanel"),
                        changed)
GLib.idle_add(lambda: (portal.authorize(), False)[1])
loop.run()
sys.exit(0 if portal.ready else 1)
