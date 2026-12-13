#!/usr/bin/python3
"""Exercise portal insertion in disposable Firefox, Konsole and Flatpak fixtures."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Thread

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QPointF, QSettings, QTimer, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest
from check_wayland import activate_window, shortcut
from panel import APP_ID, Panel

PAGE = b"""<!doctype html><meta charset="utf-8"><title>Emoji Paneli test</title>
<textarea id="field">before selected after</textarea>
<script>
field.focus();
field.setSelectionRange(7, 15);
field.oninput = () => fetch("/result", {method:"POST", body:field.value});
</script>"""


# Freedesktop Platform ships GTK 3 and Python, but no PyGObject.
FLATPAK_EDITOR = """
import ctypes as C

gtk = C.CDLL("libgtk-3.so.0")
glib = C.CDLL("libglib-2.0.so.0")
gobject = C.CDLL("libgobject-2.0.so.0")
Ptr, Int, Text = C.c_void_p, C.c_int, C.c_char_p
Signal = C.CFUNCTYPE(None, Ptr, Ptr)
Once = C.CFUNCTYPE(Int, Ptr)

def api(library, name, result, *args):
    method = getattr(library, name)
    method.restype = result
    method.argtypes = args
    return method

api(glib, "g_set_prgname", None, Text)(b"io.github.local.EmojiPanel.FlatpakFixture")
api(gtk, "gtk_init", None, Ptr, Ptr)(None, None)
window = api(gtk, "gtk_window_new", Ptr, Int)(0)
entry = api(gtk, "gtk_entry_new", Ptr)()
api(gtk, "gtk_window_set_title", None, Ptr, Text)(window, b"Emoji Panel Flatpak GTK test")
api(gtk, "gtk_window_set_default_size", None, Ptr, Int, Int)(window, 450, 90)
api(gtk, "gtk_entry_set_text", None, Ptr, Text)(entry, b"before selected after")
api(gtk, "gtk_container_add", None, Ptr, Ptr)(window, entry)
read = api(gtk, "gtk_entry_get_text", Text, Ptr)

@Signal
def changed(widget, _data):
    print(read(widget).decode(), flush=True)

@Once
def select(_data):
    api(gtk, "gtk_widget_grab_focus", None, Ptr)(entry)
    api(gtk, "gtk_editable_select_region", None, Ptr, Int, Int)(entry, 7, 15)
    return 0

api(gobject, "g_signal_connect_data", C.c_ulong, Ptr, Text, Signal, Ptr, Ptr, Int)(
    entry, b"changed", changed, None, None, 0)
api(gtk, "gtk_widget_show_all", None, Ptr)(window)
api(gtk, "gtk_window_present", None, Ptr)(window)
api(glib, "g_timeout_add", C.c_uint, C.c_uint, Once, Ptr)(250, select, None)
api(gtk, "gtk_main", None)()
"""


def start_browser(workdir, result):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(PAGE)

        def do_POST(self):
            result.write_bytes(self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(204)
            self.end_headers()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    profile = workdir / "profile"
    profile.mkdir()
    (profile / "user.js").write_text(
        'user_pref("browser.aboutwelcome.enabled", false);\n'
        'user_pref("browser.shell.checkDefaultBrowser", false);\n'
        'user_pref("browser.startup.homepage_override.mstone", "ignore");\n'
        'user_pref("datareporting.policy.dataSubmissionEnabled", false);\n'
    )
    return subprocess.Popen(["firefox", "--no-remote", "--profile", str(profile),
                             f"http://127.0.0.1:{server.server_port}/"],
                            env=dict(os.environ, MOZ_ENABLE_WAYLAND="1")), server


def start_terminal(workdir, result):
    code = (
        "import os,sys,tty,time; from pathlib import Path; "
        "tty.setraw(0); print('Ready', flush=True); "
        "Path(sys.argv[1]).write_bytes(os.read(0, 4096)); time.sleep(20)"
    )
    env = dict(os.environ, XDG_CONFIG_HOME=str(workdir / "config"))
    env.pop("QT_WAYLAND_SHELL_INTEGRATION", None)
    return subprocess.Popen(["konsole", "--separate", "-e", sys.executable, "-c", code, str(result)], env=env), None


def start_flatpak(workdir, result):
    refs = subprocess.check_output(["flatpak", "list", "--runtime", "--columns=ref"], text=True)
    runtime = sorted(ref for ref in refs.splitlines() if ref.startswith("org.freedesktop.Platform/"))[-1]
    (workdir / "files").mkdir()
    (workdir / "var").mkdir()
    (workdir / "files/entry.py").write_text(FLATPAK_EDITOR)
    (workdir / "metadata").write_text(
        "[Application]\nname=io.github.local.EmojiPanel.FlatpakFixture\n"
        f"runtime={runtime}\nsdk={runtime.replace('Platform', 'Sdk')}\n"
    )
    with result.open("w") as output:
        process = subprocess.Popen([
            "flatpak", "build", "--runtime", "--die-with-parent", "--socket=wayland",
            f"--env=WAYLAND_DISPLAY={os.environ['WAYLAND_DISPLAY']}", "--env=GDK_BACKEND=wayland",
            str(workdir), "python3", "/app/entry.py",
        ], stdout=output)
    return process, None


def check(mode, directory):
    app = QGuiApplication([])
    app.setDesktopFileName(APP_ID)
    app.setQuitOnLastWindowClosed(False)
    class TestPanel(Panel):
        def paste_sent(self, transfer, glyph, ok):
            super().paste_sent(transfer, glyph, ok)
            print(f"{mode}: portal tuş olaylarını {'gönderdi' if ok else 'tamamlayamadı'}", flush=True)

    panel = TestPanel(app)
    panel.catalogue.settings = QSettings(str(directory / "recent.ini"), QSettings.Format.IniFormat)
    process = None
    server = None
    result = directory / "result"
    expected_app = {"firefox": "firefox", "konsole": "konsole", "flatpak": "zenity"}[mode]
    expected = {"firefox": "before 🧑🏽‍🚀 after", "konsole": "🧑🏽‍🚀",
                "flatpak": "before 🧑🏽‍🚀 after"}[mode]
    status = 1

    def finished(error=None):
        nonlocal status
        if error:
            print(f"{mode}: {error}", flush=True)
        else:
            status = 0
            print(f"{mode}: odak ve otomatik emoji girişi doğrulandı", flush=True)
        app.exit(0)

    def verify():
        actual = result.read_text() if result.exists() else None
        if mode == "flatpak" and actual is not None:
            actual = next(reversed(actual.splitlines()), "")
        if actual != expected:
            finished(f"beklenen {expected!r}, alınan {actual!r}, panel açık={panel.window.isVisible()}, süreç={process.poll()}, durum={panel.status!r}")
            return
        finished()

    def select():
        if not panel.window.isActive():
            finished("panel açılırken arama odağı alınmadı")
            return
        panel.filter("🧑🏽‍🚀", 1, 0)
        # Mouse selection exercises the actual GridView delegate.
        grid = panel.window.findChild(QQuickItem, "emojiGrid")
        QTest.mouseClick(panel.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         grid.mapToScene(QPointF(20, 20)).toPoint())
        QTimer.singleShot(2200, verify)

    def go(_):
        identities = (panel.class_name, panel.desktop_name)
        print(f"{mode}: hedef {identities}, portal={panel.portal.ready}", flush=True)
        matches = any(expected_app in name for name in identities)
        if mode == "flatpak":
            matches |= "io.github.local.emojipanel.flatpakfixture" in identities
        if not matches:
            panel.cancel()
            QTimer.singleShot(500, lambda: finished("test hedefi odakta değildi; tuş gönderilmedi"))
            return
        QTimer.singleShot(350, select)

    def authorization():
        nonlocal process, server
        if panel.portal.ready and process is None:
            start = {"firefox": start_browser, "konsole": start_terminal, "flatpak": start_flatpak}[mode]
            process, server = start(directory, result)
            if mode == "firefox":
                QTimer.singleShot(3700, lambda: activate_window(panel.bus, "Emoji Paneli test"))
            QTimer.singleShot(3900 if mode == "firefox" else 1100, shortcut)
        elif panel.portal.error:
            finished(panel.portal.error)

    panel.opening.connect(go)
    panel.authorizationChanged.connect(authorization)
    QTimer.singleShot(100, panel.portal.authorize)
    QTimer.singleShot(60000, lambda: finished("zaman aşımı"))
    app.exec()
    if process and process.poll() is None:
        process.terminate()
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
    if server:
        server.shutdown()
    return status


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in {"firefox", "konsole", "flatpak"}:
        sys.exit("check_apps.py firefox|konsole|flatpak")
    os.environ["QT_QPA_PLATFORM"] = "wayland"
    os.environ["QT_WAYLAND_SHELL_INTEGRATION"] = "layer-shell"
    with tempfile.TemporaryDirectory(prefix="emoji-panel-app-test-") as workdir:
        sys.exit(check(sys.argv[1], Path(workdir)))
