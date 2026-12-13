#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)

if (( EUID == 0 )); then
    printf '%s\n' "Run this installer as your Plasma desktop user, without sudo." >&2
    exit 1
fi

if [[ ${1:-} == --uninstall && $# == 1 ]]; then
    exec /usr/bin/python3 "$root/install.py" --uninstall
fi

if (( $# != 0 )); then
    printf 'Usage: %s [--uninstall]\n' "$0" >&2
    exit 2
fi

desktop=${XDG_CURRENT_DESKTOP:-}
if [[ ${XDG_SESSION_TYPE:-} != wayland || ":${desktop,,}:" != *:kde:* ]]; then
    printf '%s\n' "Open a terminal inside a KDE Plasma Wayland session and run the installer there." >&2
    exit 1
fi

if [[ -r /etc/os-release ]] && grep -qx 'ID=fedora' /etc/os-release &&
    command -v dnf >/dev/null && command -v rpm >/dev/null; then
    packages=(
        python3-pyside6 python3-gobject-base qt6-qtbase-gui
        kf6-kirigami kf6-kconfig kf6-kpackage kf6-ksvg kf6-kwindowsystem
        layer-shell-qt libplasma libwayland-client xdg-desktop-portal-kde
        google-noto-color-emoji-fonts
    )
    missing=()
    for package in "${packages[@]}"; do
        if ! rpm -q --quiet "$package"; then
            missing+=("$package")
        fi
    done
    if (( ${#missing[@]} )); then
        printf '%s\n' "Installing missing Fedora packages with dnf."
        sudo dnf install "${missing[@]}"
    fi
fi

for command in busctl kpackagetool6 kwriteconfig6; do
    if ! command -v "$command" >/dev/null; then
        printf 'Missing %s. See the system requirements in README.md.\n' "$command" >&2
        exit 1
    fi
done

if ! /usr/bin/python3 -c 'from gi.repository import Gio; from PySide6 import QtQml, QtQuick'; then
    printf '%s\n' "Install PyGObject and PySide6 for the system Python, then run this installer again." >&2
    exit 1
fi

exec /usr/bin/python3 "$root/install.py"
