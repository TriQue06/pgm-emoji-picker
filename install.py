#!/usr/bin/python3
"""Install or roll back the user-scoped KWin and D-Bus integration."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from time import monotonic, sleep

from gi.repository import Gio, GLib

ROOT = Path(__file__).resolve().parent
APP = "io.github.local.EmojiPanel"
NAME = "pgm emoji picker"
PLUGIN = "local-emoji-panel"
ACTION = "Local Emoji Panel"
KEYBOARD_ACTION = "Local Emoji Panel Keyboard"
FOCUS_ACTION = "Local Emoji Panel Focus"
STANDARD = "org.kde.plasma.emojier.desktop"
PERIOD = 0x1000002E
OLD_KEYBOARD_KEY = 0x1200002E
KEYBOARD_KEY = 0x12000020
HOME = Path.home()
DATA = Path(os.environ.get("XDG_DATA_HOME", HOME / ".local/share"))
STATE = Path(os.environ.get("XDG_STATE_HOME", HOME / ".local/state")) / PLUGIN
BUS = Gio.bus_get_sync(Gio.BusType.SESSION)
NO_FLAGS = Gio.DBusCallFlags.NONE
ACCEL = "org.kde.KGlobalAccel"
desktop = DATA / "applications" / f"{APP}.desktop"
service = DATA / "dbus-1/services" / f"{APP}.service"
marker = STATE / "installation.json"
package = DATA / "kwin/scripts" / PLUGIN


def dbus(dest, path, interface, method, signature="()", args=()):
    return BUS.call_sync(dest, path, interface, method, GLib.Variant(signature, args),
                         None, NO_FLAGS, 5000, None).unpack()


def accel(method, signature, args):
    return dbus("org.kde.kglobalaccel", "/kglobalaccel", ACCEL, method, signature, args)


def run(*args):
    subprocess.run(args, check=True)


def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as handle:
        handle.write(content)
    Path(handle.name).replace(path)


def reload_bus():
    dbus("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "ReloadConfig")


def stop_panel():
    try:
        BUS.call_sync(APP, "/io/github/local/EmojiPanel", APP, "Stop", None, None,
                      Gio.DBusCallFlags.NO_AUTO_START, 2000, None)
    except GLib.Error as error:
        if not any(error.matches(Gio.dbus_error_quark(), code) for code in (
                Gio.DBusError.SERVICE_UNKNOWN, Gio.DBusError.NAME_HAS_NO_OWNER, Gio.DBusError.UNKNOWN_METHOD)):
            raise
        return
    deadline = monotonic() + 2
    while monotonic() < deadline:
        running, = dbus("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                        "NameHasOwner", "(s)", (APP,))
        if not running:
            return
        sleep(0.05)
    raise SystemExit(f"{NAME} did not stop. Close it and run the installer again.")


def activate_script(enabled):
    command = ["kwriteconfig6", "--file", "kwinrc", "--group", "Plugins", "--key", PLUGIN + "Enabled"]
    run(*command, "--type", "bool", "true") if enabled else run(*command, "--delete")
    dbus("org.kde.KWin", "/KWin", "org.kde.KWin", "reconfigure")
    if enabled:
        dbus("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", "start")


def assign(action, values):
    accel("setForeignShortcut", "(asai)", (action, values))


def wait_for_shortcut():
    deadline = monotonic() + 5
    while monotonic() < deadline:
        owners, = accel("getGlobalShortcutsByKey", "(i)", (PERIOD,))
        if any(item[0] == ACTION and item[2] == "kwin" for item in owners):
            return True
        sleep(0.1)
    return False


def uninstall():
    if not marker.exists():
        raise SystemExit("No installation record was found for this picker.")
    previous = json.loads(marker.read_text())
    stop_panel()
    activate_script(False)
    dbus("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", "unloadScript", "(s)", (PLUGIN,))
    for action in (ACTION, KEYBOARD_ACTION, FOCUS_ACTION):
        accel("unregister", "(ss)", ("kwin", action))
    # Restore the original emoji binding without overwriting subsequent shortcut edits.
    owners, = accel("getGlobalShortcutsByKey", "(i)", (PERIOD,))
    shortcut_restored = previous["removed"] and not owners
    if shortcut_restored:
        action = [STANDARD, "_launch", "", ""]
        current, = accel("shortcut", "(as)", (action,))
        assign(action, list(dict.fromkeys([*current, PERIOD])))
    if package.exists():
        run("kpackagetool6", "-t", "KWin/Script", "-r", PLUGIN)
    desktop.unlink(missing_ok=True)
    service.unlink(missing_ok=True)
    reload_bus()
    marker.unlink()
    print(f"{NAME} removed.")
    if shortcut_restored:
        print("Meta + . was restored to Plasma's emoji picker.")
    elif previous["removed"] and not any(item[2] == STANDARD for item in owners):
        print("Meta + . is assigned elsewhere. That assignment was preserved.")


def install():
    if os.environ.get("XDG_SESSION_TYPE") != "wayland":
        raise SystemExit("Run the installer from a KDE Plasma Wayland session.")
    if "\n" in str(ROOT) or "%" in str(ROOT):
        raise SystemExit("The checkout path cannot contain a newline or a percent sign.")
    owners, = accel("getGlobalShortcutsByKey", "(i)", (PERIOD,))
    if any((item[2], item[0]) not in {(STANDARD, "_launch"), ("kwin", ACTION)} for item in owners):
        raise SystemExit("Meta + . is assigned to another action. Its binding was preserved.")
    fresh = not marker.exists()
    if fresh and (package.exists() or desktop.exists() or service.exists()):
        raise SystemExit("Another installation with this application ID already exists.")
    if not fresh:
        stop_panel()
    action = [STANDARD, "_launch", "", ""]
    current, = accel("shortcut", "(as)", (action,))
    quoted = json.dumps(str(ROOT / "panel.py"), ensure_ascii=False)
    write(marker, json.dumps({"removed": PERIOD in current}) if fresh else marker.read_text())
    write(service, f"[D-BUS Service]\nName={APP}\nExec=/usr/bin/python3 {quoted}\n")
    write(desktop, f"""[Desktop Entry]
Type=Application
Name={NAME}
Comment=Search and insert emoji
Comment[tr]=Emoji ara ve ekle
Exec=/usr/bin/busctl --user call org.kde.kglobalaccel /component/kwin org.kde.kglobalaccel.Component invokeShortcut s "Local Emoji Panel"
Icon=face-smile
Categories=Utility;Accessibility;
Actions=Authorize;

[Desktop Action Authorize]
Name=Grant KDE keyboard permission
Name[tr]=KDE klavye izni ver
Exec=/usr/bin/busctl --user call {APP} /io/github/local/EmojiPanel {APP} Authorize
""")
    reload_bus()
    if PERIOD in current:
        assign(action, [key for key in current if key != PERIOD])
    run("kpackagetool6", "-t", "KWin/Script", "-u" if package.exists() else "-i", str(ROOT / "kwin"))
    dbus("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", "unloadScript", "(s)", (PLUGIN,))
    activate_script(True)
    if not wait_for_shortcut():
        if fresh:
            uninstall()
        raise SystemExit("KWin did not activate the shortcut. Rerun the installer or sign out and back in to Plasma.")
    print(f"Press Meta + . to open {NAME}.")
    keyboard_owners, = accel("getGlobalShortcutsByKey", "(i)", (KEYBOARD_KEY,))
    keyboard_action = ["kwin", KEYBOARD_ACTION, "", ""]
    current_keyboard, = accel("shortcut", "(as)", (keyboard_action,))
    if current_keyboard == [OLD_KEYBOARD_KEY] and not keyboard_owners:
        assign(keyboard_action, [KEYBOARD_KEY])
        keyboard_owners, = accel("getGlobalShortcutsByKey", "(i)", (KEYBOARD_KEY,))
    if any(item[0] == KEYBOARD_ACTION and item[2] == "kwin" for item in keyboard_owners):
        print("Meta + Shift + Space also focuses the picker.")


if __name__ == "__main__":
    if sys.argv[1:] == ["--uninstall"]:
        uninstall()
    elif not sys.argv[1:]:
        install()
    else:
        raise SystemExit("Usage: ./install.py [--uninstall]")
