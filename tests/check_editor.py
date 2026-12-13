#!/usr/bin/python3
"""Exercise selected-text replacement in a disposable graphical editor document."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PySide6.QtCore import QSettings, QTimer, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtTest import QTest
from check_wayland import shortcut
from panel import APP_ID, Panel


def check(mode, binary, directory):
    app = QGuiApplication([])
    app.setDesktopFileName(APP_ID)
    app.setQuitOnLastWindowClosed(False)
    calls = 0

    class TestPanel(Panel):
        def finish(self):
            super().finish()
            if calls == 1:
                QTimer.singleShot(250, lambda: key_chord(0xffe3, ord("a")))
                QTimer.singleShot(530, lambda: shortcut(keyboard=True))

        def paste_sent(self, transfer, glyph, ok):
            super().paste_sent(transfer, glyph, ok)
            if not ok:
                done("KDE portalı yapıştırma tuşlarını gönderemedi")
                return
            QTimer.singleShot(1200, lambda: key_chord(0xffe3, ord("s")))
            QTimer.singleShot(1950, verify)

    panel = TestPanel(app)
    panel.catalogue.settings = QSettings(str(directory / "recent.ini"), QSettings.Format.IniFormat)
    process = None
    document = directory / "emoji-panel-editor-test.txt"
    document.write_text("before selected after\n")
    status = 1

    def key_chord(modifier, key):
        for code, state in ((modifier, 1), (key, 1), (key, 0), (modifier, 0)):
            panel.portal.call("NotifyKeyboardKeysym", "(oa{sv}iu)", (panel.portal.handle, {}, code, state),
                              lambda _reply, _error: None)

    def done(error=None):
        nonlocal status
        if error:
            print(f"{mode}: {error}", flush=True)
        else:
            status = 0
            print(f"{mode}: KWin kısayolu ve Enter ile seçili metin değişimi doğrulandı", flush=True)
        app.exit(0)

    def verify():
        value = document.read_text().strip()
        done(None if value == "🧑🏽‍🚀" else f"beklenen emoji kaydedilmedi: {value!r}")

    def choose():
        if not panel.window.isActive():
            done("panel odaklanmadı")
            return
        panel.filter("🧑🏽‍🚀", 1, 0)
        QTest.keyClick(panel.window, Qt.Key.Key_Return)

    def go(_):
        nonlocal calls
        calls += 1
        print(f"{mode}: hedef {panel.class_name}, {panel.desktop_name}, geçiş={calls}", flush=True)
        if mode not in panel.class_name and mode not in panel.desktop_name:
            panel.cancel()
            done("test hedefi odakta değildi; tuş gönderilmedi")
        elif calls == 1:
            QTimer.singleShot(350, shortcut)
        else:
            QTimer.singleShot(300, choose)

    def authorization():
        nonlocal process
        if panel.portal.ready and process is None:
            env = dict(os.environ, XDG_CONFIG_HOME=str(directory / "config"),
                       XDG_CACHE_HOME=str(directory / "cache"), XDG_DATA_HOME=str(directory / "data"))
            if mode == "idea":
                properties = directory / "idea.properties"
                properties.write_text("".join(f"idea.{kind}.path={directory / name}\n"
                                              for kind, name in (("config", "config"), ("system", "cache"),
                                                                 ("plugins", "plugins"), ("log", "logs"))))
                env["IDEA_PROPERTIES"] = str(properties)
                vm_options = directory / "idea.vmoptions"
                default_options = Path(binary).parent / "idea64.vmoptions"
                vm_options.write_text(default_options.read_text() + "\n-Djb.consents.confirmation.enabled=false\n")
                env["IDEA_VM_OPTIONS"] = str(vm_options)
            env.pop("QT_WAYLAND_SHELL_INTEGRATION", None)
            command = [binary, "-e", str(document)] if mode == "idea" else [binary, str(document)]
            process = subprocess.Popen(command, env=env)
            QTimer.singleShot(17000 if mode == "idea" else 1400, shortcut)
        elif panel.portal.error:
            done(panel.portal.error)

    panel.opening.connect(go)
    panel.authorizationChanged.connect(authorization)
    QTimer.singleShot(100, panel.portal.authorize)
    QTimer.singleShot(45000, lambda: done("test zaman aşımı"))
    app.exec()
    if process and process.poll() is None:
        process.terminate()
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
    return status


if __name__ == "__main__":
    os.environ["QT_QPA_PLATFORM"] = "wayland"
    os.environ["QT_WAYLAND_SHELL_INTEGRATION"] = "layer-shell"
    with tempfile.TemporaryDirectory(prefix="emoji-panel-editor-test-") as workdir:
        sys.exit(check(sys.argv[1], sys.argv[2], Path(workdir)))
