# pgm emoji picker

A keyboard-first emoji picker for KDE Plasma on Wayland. Press **Meta + .**, type in Turkish or English, and choose an emoji with **Enter** or the mouse. The picker follows the active Plasma theme, keeps your recent emoji locally, and offers skin-tone and hair filters in a separate variants menu.

## Install

Open Konsole or another terminal in your **KDE Plasma Wayland** session and run this one line as your regular user. Git is required for the download.

```bash
git clone --depth 1 https://github.com/TriQue06/pgm-emoji-picker.git "$HOME/pgm-emoji-picker" && "$HOME/pgm-emoji-picker/install.sh"
```

On Fedora KDE, the installer asks for `sudo` only if it needs to install missing packages with `dnf`. It registers a user-level application and KWin shortcut. If **Meta + .** is assigned to Plasma's default emoji picker, the installer switches it to pgm. If another application owns the shortcut, the installer stops and preserves that binding.

Press **Meta + .** after setup. If KDE asks for keyboard access to insert emoji, approve it or choose **Klavye izni ver** in the picker. Keep the checkout in place while the picker is installed, since the desktop launcher runs the files from that directory.

### System requirements

Tested on **Fedora 45 KDE Plasma 6.8.4 with Wayland**. Other recent KDE Plasma 6 systems can build from the same checkout using their system packages. Compatibility on other distributions has not been verified.

- System Python 3, PyGObject with Gio, and PySide6 with Qt Quick and Wayland support. Use matching system Qt packages for the KDE QML modules.
- KDE LayerShellQt, Kirigami, KSvg, Plasma Components, KWindowSystem, and the `kpackagetool6`, `kwriteconfig6`, and `busctl` commands.
- KWin with Wayland `ext-data-control-v1` and the KDE Remote Desktop portal. An emoji font such as Noto Color Emoji is recommended.

## Use

| Action | Key or control |
| --- | --- |
| Open and search | **Meta + .**, then type |
| Move through results | Arrow keys |
| Switch categories | **Ctrl + Left / Right** |
| Insert | **Enter** or click a result |
| Close and return to the previous window | **Esc** or **Meta + .** |
| Choose skin tone or hair | **Emoji varyantları**, beside the search box |

Emoji insertion temporarily uses the clipboard to paste into the target application. It saves and restores the previous clipboard when the picker still owns it. If the clipboard cannot be preserved safely, the picker reports that and stops the insertion.

## Update or uninstall

```bash
git -C "$HOME/pgm-emoji-picker" pull --ff-only && "$HOME/pgm-emoji-picker/install.sh"
```

```bash
"$HOME/pgm-emoji-picker/install.sh" --uninstall
```

Uninstallation removes the user-level integration and restores Plasma's original emoji shortcut if pgm took it and the key is free. You can delete or move the checkout after uninstalling.

## Türkçe

**KDE Plasma Wayland** oturumunda yukarıdaki tek satırlık komutu terminalde çalıştırın. Fedora’da eksik paketler için kurucu gerektiğinde `sudo` ister. **Meta + .** ile paneli açıp doğrudan aramaya yazın. **Enter** veya tıklama emojiyi ekler. **Esc** önceki pencereye döner. Ten rengi ve saç filtreleri aramanın yanındaki **Emoji varyantları** düğmesinde. Panele klavye izni gerektiğinde KDE’nin onay penceresini kullanın.

## Data and development

The offline catalogue contains Unicode Emoji 18.0 sequences and CLDR 49 search annotations. The nine browsing categories follow the emoji order verified against Gboard 18.8.3. The app uses Plasma controls and the system emoji font. [Unicode Emoji](https://unicode.org/reports/tr51/) · [CLDR 49](https://cldr.unicode.org/downloads/cldr-49) · [Gboard reference version](https://apkpure.net/gboard-the-google-keyboard-app/com.google.android.inputmethod.latin/download/18.8.3.1022711984-release-arm64-v8a)

Check the catalogue and search locally with `/usr/bin/python3 tests/check_catalogue.py`. The Wayland integration test in `tests/check_wayland.py` uses a temporary editor and the KDE keyboard portal. Stop the running picker before launching that test.

Project code is covered by the [MIT license](LICENSE). The Unicode and CLDR data carry the [Unicode license](data/UNICODE-LICENSE.txt).
