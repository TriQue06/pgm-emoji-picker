#!/usr/bin/python3
"""Exercise real Wayland focus, portal paste and MIME restoration in a disposable editor.

Run after stopping the panel process. The portal may display its KDE approval dialog.
"""
import fcntl
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from time import monotonic

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from gi.repository import Gio, GLib
from PySide6.QtCore import QEvent, QPointF, QSettings, QTimer, Qt
from PySide6.QtGui import QGuiApplication, QRegion
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPlainTextEdit

from panel import APP_ID, Panel
from clipboard import Clipboard

EDITOR_TITLE = "Emoji Paneli — test düzenleyicisi"


def editor(report):
    app = QApplication([])
    app.setDesktopFileName("io.github.local.EmojiPanel.TestEditor")
    class Editor(QPlainTextEdit):
        def event(self, event):
            if event.type() in (QEvent.Type.WindowActivate, QEvent.Type.WindowDeactivate):
                report.with_suffix(".focus").write_text(str(event.type() == QEvent.Type.WindowActivate))
            return super().event(event)

    text = Editor("before selected after")
    text.setWindowTitle(EDITOR_TITLE)
    text.resize(500, 140)
    cursor = text.textCursor()
    cursor.setPosition(7)
    cursor.setPosition(15, cursor.MoveMode.KeepAnchor)
    text.setTextCursor(cursor)
    text.textChanged.connect(lambda: report.write_text(text.toPlainText()))
    text.show()
    text.setFocus()
    return app.exec()


def shortcut(keyboard=False):
    subprocess.run(["busctl", "--user", "call", "org.kde.kglobalaccel", "/component/kwin",
                    "org.kde.kglobalaccel.Component", "invokeShortcut", "s", "Local Emoji Panel Keyboard" if keyboard else "Local Emoji Panel"],
                   check=True)


def activate_window(bus, title):
    dest, path, interface = "org.kde.KWin", "/WindowsRunner", "org.kde.krunner1"
    flags = Gio.DBusCallFlags.NONE
    matches, = bus.call_sync(dest, path, interface, "Match", GLib.Variant("(s)", (title,)),
                             None, flags, 1500, None).unpack()
    target = next((match[0] for match in matches if match[1].startswith(title)), None)
    if target:
        bus.call_sync(dest, path, interface, "Run", GLib.Variant("(ss)", (target, "")),
                      None, flags, 1500, None)


def test_keyboard():
    """Use the already permitted Linux uinput device for KWin's keyboard event path."""
    fd = os.open("/dev/uinput", os.O_WRONLY | os.O_CLOEXEC)
    write_ioctl = 0x40000000 | ord("U") << 8
    try:
        fcntl.ioctl(fd, write_ioctl | 4 << 16 | 100, 1)  # UI_SET_EVBIT, EV_KEY
        for key in (*range(1, 58), 125):
            fcntl.ioctl(fd, write_ioctl | 4 << 16 | 101, key)  # UI_SET_KEYBIT
        setup = struct.pack("@HHHH80sI", 3, 0x1234, 0x0765, 1, b"Emoji Panel integration keyboard", 0)
        fcntl.ioctl(fd, write_ioctl | len(setup) << 16 | 3, setup)  # UI_DEV_SETUP
        fcntl.ioctl(fd, ord("U") << 8 | 1)  # UI_DEV_CREATE
    except OSError:
        os.close(fd)
        raise
    return fd


def integration(directory):
    app = QGuiApplication([])
    app.setDesktopFileName(APP_ID)
    app.setQuitOnLastWindowClosed(False)
    panel = Panel(app)
    panel.catalogue.settings = QSettings(str(directory / "recent.ini"), QSettings.Format.IniFormat)
    baseline = None
    status = 1
    fixture = None
    keyboard_fd = None
    dot_keycode = 52
    shortcut_test = False
    sentinel = {b"text/plain": b"emoji panel test original", b"text/plain;charset=utf-8": b"emoji panel test original",
                b"text/html": b"<em>emoji panel test original</em>", Clipboard.SECRET: b"test"}
    report = directory / "editor.txt"
    burst = ("😂", "🧑🏽‍🚀", "🇹🇷", "😂", "😂", "🧑🏽‍🚀")
    burst_text = "".join(burst)

    def end(error=None):
        nonlocal status
        if error:
            print(error, flush=True)
        else:
            status = 0
            print("Wayland fare seçimi, açık kalan panel, Enter, Escape, odak ve çok biçimli pano geri yükleme OK.", flush=True)
        if baseline is not None:
            panel.clipboard.publish(baseline)
            panel.clipboard.synchronize(lambda: QTimer.singleShot(250, lambda: app.exit(0)))
        else:
            app.exit(0)

    def compare(result):
        focus_and_replacement = (report.exists() and report.read_text() == f"before {burst_text}😂 after"
                                 and panel.window.isVisible() and panel.window.isActive())
        formats = {} if result is None else result[1]
        print("Fixture:", report.read_text() if report.exists() else "no input",
              "MIME:", {name.decode(): formats.get(name) == value for name, value in sentinel.items()},
              "portal:", panel.portal.ready, "visible:", panel.window.isVisible(), flush=True)
        if not focus_and_replacement or not all(formats.get(name) == value for name, value in sentinel.items()):
            end("Wayland entegrasyon testi başarısız.")
        else:
            escape()

    def escape():
        if not panel.window.isActive():
            end("Escape testi için panel odaklanmadı.")
            return
        options = panel.window.findChild(QQuickItem, "emojiVariantOptions")
        tones = panel.window.findChild(QQuickItem, "emojiTone")
        hair = panel.window.findChild(QQuickItem, "emojiHair")
        if tones.isVisible() or hair.isVisible():
            end("Varyant kontrolleri panel açıldığında gizli değildi.")
            return
        click(options, QPointF(options.width() / 2, options.height() / 2))
        if not tones.isVisible() or not hair.isVisible():
            end("Varyant düğmesi ten rengi ve saç kontrollerini açmadı.")
            return
        click(tones, QPointF(tones.width() / 2, tones.height() / 2))
        if not tones.property("popupVisible"):
            end("Ten rengi açılır listesi açılamadı.")
            return
        QTest.keyClick(panel.window, Qt.Key.Key_Escape)
        QTimer.singleShot(300, keycode_shortcut)

    def keycode_shortcut():
        nonlocal keyboard_fd, dot_keycode
        if panel.window.isVisible():
            end("Escape paneli kapatmadı.")
            return
        if not os.access("/dev/uinput", os.W_OK):
            print("Evdev kısayolu atlandı: çalışma kullanıcısının /dev/uinput erişimi yok.", flush=True)
            end()
            return
        def layouts(method):
            return panel.bus.call_sync("org.kde.KWin", "/Layouts", "org.kde.KeyboardLayouts", method,
                                       None, None, Gio.DBusCallFlags.NONE, 1500, None).unpack()[0]

        layout = layouts("getLayoutsList")[layouts("getLayout")][0]
        if layout == "tr":
            dot_keycode = 53  # Turkish Q places the period on the US slash key.
        try:
            keyboard_fd = test_keyboard()
        except OSError as error:
            end(f"Evdev test klavyesi oluşturulamadı: {error}")
            return
        QTimer.singleShot(800, open_with_keycodes)

    def emit_shortcut(keyboard=False):
        modifiers = (125, 42) if keyboard else (125,)  # KEY_LEFTMETA, KEY_LEFTSHIFT
        keycode = 57 if keyboard else dot_keycode  # KEY_SPACE in keyboard mode
        events = [(key, 1) for key in modifiers] + [(keycode, 1), (keycode, 0)]
        events.extend((key, 0) for key in reversed(modifiers))
        for key, state in events:
            os.write(keyboard_fd, struct.pack("@llHHi", 0, 0, 1, key, state))
            os.write(keyboard_fd, struct.pack("@llHHi", 0, 0, 0, 0, 0))

    def open_with_keycodes():
        nonlocal shortcut_test
        if report.with_suffix(".focus").read_text() != "True":
            end("Evdev testi için düzenleyici odakta değildi; tuş gönderilmedi.")
            return
        shortcut_test = True
        emit_shortcut()
        QTimer.singleShot(500, close_with_keycodes)

    def close_with_keycodes():
        if not panel.window.isVisible() or not panel.window.isActive():
            end("Evdev Meta + . paneli arama odağıyla açmadı.")
            return
        for state in (1, 0):
            os.write(keyboard_fd, struct.pack("@llHHi", 0, 0, 1, 34, state))
            os.write(keyboard_fd, struct.pack("@llHHi", 0, 0, 0, 0, 0))
        QTimer.singleShot(100, verify_search_and_close)

    def verify_search_and_close():
        search = panel.window.findChild(QQuickItem, "emojiSearch")
        if search.property("text") != "g" or report.read_text() != f"before {burst_text}😂 after":
            end("Fiziksel arama tuşu yalnızca panele ulaşmadı.")
            return
        emit_shortcut()
        QTimer.singleShot(400, verify_keycode)

    def verify_keycode():
        if panel.window.isVisible():
            end("Evdev Meta + . paneli kapatmadı.")
        else:
            print("Meta + . fiziksel tuş eşdeğeriyle açma ve kapama doğrulandı.", flush=True)
            emit_shortcut(keyboard=True)
            QTimer.singleShot(450, verify_keyboard_shortcut)

    def verify_keyboard_shortcut():
        if panel.window.isVisible() and panel.window.isActive():
            print("Meta + Shift + Boşluk klavye kipi fiziksel tuş eşdeğeriyle doğrulandı.", flush=True)
        else:
            print("Meta + Shift + Boşluk fiziksel tuş eşdeğeri klavye kipini açmadı.", flush=True)
        end()

    def stocked(initial):
        nonlocal baseline, fixture
        if initial is None:
            end("Önceki pano içeriği okunamadı.")
            return
        baseline = initial[1]
        baseline.pop(b"application/x-kde-onlyReplaceEmpty", None)
        panel.clipboard.publish(sentinel)
        fixture = subprocess.Popen([sys.executable, __file__, "--editor", str(report)])
        QTimer.singleShot(800, activate_fixture)

    def activate_fixture():
        activate_window(panel.bus, EDITOR_TITLE)
        QTimer.singleShot(100, shortcut)

    def shown(_category):
        print("Target:", panel.class_name, panel.desktop_name, panel.target, flush=True)
        if panel.class_name != "io.github.local.emojipanel.testeditor":
            end("Test düzenleyicisi etkin değil; tuş gönderilmedi.")
            return
        if not shortcut_test:
            QTimer.singleShot(300, choose)

    def choose():
        search = panel.window.findChild(QQuickItem, "emojiSearch")
        if not panel.window.isActive() or not search.hasActiveFocus():
            end("Meta + . arama alanına odaklanmadı.")
            return
        frame_mask = panel.window.property("frameMask")
        if not isinstance(frame_mask, QRegion) or frame_mask.isEmpty():
            end("Plasma pencere çerçevesi maskesi yüklenmedi.")
            return
        QTest.keyClick(panel.window, Qt.Key.Key_G)
        if search.property("text") != "g" or report.exists():
            end("Arama harfi panelde kalmadı.")
            return
        search.setProperty("text", "")
        panel.window.setProperty("category", 1)
        grid = panel.window.findChild(QQuickItem, "emojiGrid")
        started = monotonic()

        def choose_glyph(glyph):
            panel.filter(glyph, 1, 0)
            click(grid, QPointF(20, 20))

        def check_burst():
            elapsed = monotonic() - started
            actual = report.read_text() if report.exists() else None
            if actual == f"before {burst_text} after" and panel.window.isVisible() and panel.window.isActive():
                print(f"{len(burst)} hızlı fare seçimi {elapsed * 1000:.0f} ms'de sırayla eklendi.", flush=True)
                panel.filter("😂", 1, 0)
                enter()
            elif elapsed >= 1.2:
                end(f"Seri fare seçimi 1,2 saniyede tamamlanmadı: {actual!r}, panel durumu: {panel.status!r}")
            else:
                QTimer.singleShot(15, check_burst)

        for index, glyph in enumerate(burst):
            QTimer.singleShot(index * 24, lambda glyph=glyph: choose_glyph(glyph))
        QTimer.singleShot(15, check_burst)

    def enter():
        if not panel.window.isActive():
            end("Panel klavye kipine geçmedi.")
            return
        QTest.keyClick(panel.window, Qt.Key.Key_Return)
        QTimer.singleShot(1550, lambda: panel.clipboard.snapshot(compare))

    def click(item, point):
        QTest.mouseClick(panel.window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                         item.mapToScene(point).toPoint())

    def authorization():
        print(f"Portal ready={panel.portal.ready}, opening={panel.portal.opening}, error={panel.portal.error}",
              flush=True)
        if panel.portal.ready:
            panel.clipboard.snapshot(stocked)
        elif panel.portal.error:
            end(panel.portal.error)

    panel.opening.connect(shown)
    panel.authorizationChanged.connect(authorization)
    QTimer.singleShot(100, panel.portal.authorize)
    QTimer.singleShot(90000, lambda: end("Entegrasyon testi zaman aşımına uğradı."))
    app.exec()
    if keyboard_fd is not None:
        os.close(keyboard_fd)
    if fixture:
        fixture.terminate()
        fixture.wait(5)
    return status


if __name__ == "__main__":
    os.environ["QT_QPA_PLATFORM"] = "wayland"
    if sys.argv[1:2] == ["--editor"]:
        os.environ.pop("QT_WAYLAND_SHELL_INTEGRATION", None)
        sys.exit(editor(Path(sys.argv[2])))
    os.environ["QT_WAYLAND_SHELL_INTEGRATION"] = "layer-shell"
    with tempfile.TemporaryDirectory(prefix="emoji-panel-test-") as workdir:
        sys.exit(integration(Path(workdir)))
