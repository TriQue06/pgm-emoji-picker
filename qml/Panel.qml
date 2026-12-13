import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.ksvg as KSvg
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.components as Plasma
import org.kde.layershell as LayerShell

Window {
    id: win
    title: appName
    flags: Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
    color: "transparent"
    width: 540
    height: 465
    minimumWidth: width
    minimumHeight: height
    visible: false
    LayerShell.Window.scope: "io.github.local.EmojiPanel"
    LayerShell.Window.anchors: LayerShell.Window.AnchorNone
    LayerShell.Window.layer: LayerShell.Window.LayerTop
    LayerShell.Window.activateOnShow: false
    LayerShell.Window.keyboardInteractivity: panel.keyboardMode
        ? LayerShell.Window.KeyboardInteractivityOnDemand : LayerShell.Window.KeyboardInteractivityNone

    readonly property alias frameMask: frame.mask
    readonly property bool filteringVariants: tones.currentIndex !== 0 || hair.currentIndex !== 0 || expanded.checked
    Kirigami.Theme.colorSet: Kirigami.Theme.Window
    onFrameMaskChanged: panel.update_window_frame()
    property int category: 1
    property bool entered: false
    property int columns: 8

    function reload() {
        panel.filter(search.text, category, tones.currentIndex, hair.currentIndex, expanded.checked)
        grid.currentIndex = grid.count > 0 ? 0 : -1
        grid.positionViewAtBeginning()
    }

    function chooseCategory(index) {
        category = (index + categoryLabels.length) % categoryLabels.length
        search.clear()
        reload()
        search.forceActiveFocus()
    }

    function applyVariants(peopleOnly) {
        if (filteringVariants && !search.text.trim() && (category === 0 || peopleOnly))
            category = 2
        reload()
    }

    function gridKey(event) {
        const offsets = {[Qt.Key_Left]: -1, [Qt.Key_Right]: 1,
                         [Qt.Key_Down]: columns, [Qt.Key_Up]: -columns,
                         [Qt.Key_PageDown]: columns * 4, [Qt.Key_PageUp]: -columns * 4}
        if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
            panel.choose(grid.currentIndex)
        } else if (event.modifiers & Qt.ControlModifier &&
                   (event.key === Qt.Key_Left || event.key === Qt.Key_Right)) {
            chooseCategory(category + offsets[event.key])
        } else if (event.key === Qt.Key_F3 || event.key === Qt.Key_Slash) {
            search.forceActiveFocus()
        } else if (grid.count && event.key in offsets) {
            grid.currentIndex = Math.max(0, Math.min(grid.count - 1, grid.currentIndex + offsets[event.key]))
            grid.positionViewAtIndex(grid.currentIndex, GridView.Contain)
        } else if (grid.count && (event.key === Qt.Key_Home || event.key === Qt.Key_End)) {
            grid.currentIndex = event.key === Qt.Key_Home ? 0 : grid.count - 1
            grid.positionViewAtIndex(grid.currentIndex, GridView.Contain)
        } else if (event.text && event.text.trim() &&
                   !(event.modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier))) {
            search.forceActiveFocus()
            search.insert(search.cursorPosition, event.text)
        } else {
            return
        }
        event.accepted = true
    }

    onActiveChanged: if (active && entered) search.forceActiveFocus(Qt.ShortcutFocusReason)
    onClosing: function(event) {
        event.accepted = false
        panel.cancel()
    }

    Connections {
        target: panel
        function onOpening(initialCategory) {
            exit.stop()
            win.entered = false
            body.opacity = 0
            search.clear()
            options.checked = false
            win.category = initialCategory
            win.reload()
            win.entered = true
            search.forceActiveFocus()
            entry.restart()
        }
        function onRecentsChanged() {
            if (win.category === 0 && !search.text.trim())
                win.reload()
        }
        function onClosing() {
            tones.popup.close()
            hair.popup.close()
            entry.stop()
            win.entered = false
            exit.restart()
        }
    }

    ParallelAnimation {
        id: entry
        NumberAnimation { target: body; property: "opacity"; to: 1; duration: 135; easing.type: Easing.OutCubic }
    }
    ParallelAnimation {
        id: exit
        NumberAnimation { target: body; property: "opacity"; to: 0; duration: 105; easing.type: Easing.InCubic }
        NumberAnimation { target: body; property: "y"; to: 5; duration: 105; easing.type: Easing.InCubic }
        onFinished: panel.animation_finished()
    }

    Shortcut { sequence: "Ctrl+Left"; onActivated: win.chooseCategory(win.category - 1) }
    Shortcut { sequence: "Ctrl+Right"; onActivated: win.chooseCategory(win.category + 1) }
    Shortcut { sequence: "F3"; onActivated: search.forceActiveFocus() }

    Item {
        id: body
        anchors.fill: parent
        opacity: 0

        KSvg.FrameSvgItem {
            id: frame
            anchors.fill: parent
            imagePath: "dialogs/background"
        }

        ColumnLayout {
            anchors.fill: parent
            anchors.leftMargin: frame.margins.left + Kirigami.Units.smallSpacing
            anchors.rightMargin: frame.margins.right + Kirigami.Units.smallSpacing
            anchors.topMargin: frame.margins.top + Kirigami.Units.smallSpacing
            anchors.bottomMargin: frame.margins.bottom + Kirigami.Units.smallSpacing
            spacing: Kirigami.Units.smallSpacing

            RowLayout {
                Layout.fillWidth: true
                spacing: 8

                Plasma.TextField {
                    id: search
                    objectName: "emojiSearch"
                    Layout.fillWidth: true
                    placeholderText: "Emoji ara"
                    Accessible.name: placeholderText
                    clearButtonShown: true
                    onTextChanged: win.reload()
                    TapHandler { onPressedChanged: if (pressed) panel.enable_keyboard() }
                    Keys.onPressed: function(event) {
                        if (event.key === Qt.Key_Down || event.key === Qt.Key_Up) {
                            if (grid.count) grid.forceActiveFocus()
                            event.accepted = true
                        } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                            panel.choose(grid.currentIndex)
                            event.accepted = true
                        }
                    }
                }

                Plasma.ToolButton {
                    id: options
                    objectName: "emojiVariantOptions"
                    checkable: true
                    icon.name: win.filteringVariants ? "view-filter" : "configure"
                    Accessible.name: "Emoji varyantları"
                    Accessible.description: win.filteringVariants ? "Varyant filtresi etkin" : ""
                    ToolTip.visible: hovered
                    ToolTip.text: Accessible.name
                }

                Plasma.ToolButton {
                    id: close
                    implicitWidth: 42
                    implicitHeight: 42
                    icon.name: "window-close"
                    Accessible.name: "Kapat"
                    ToolTip.visible: hovered
                    ToolTip.text: "Kapat (Esc)"
                    onClicked: panel.cancel()
                }
            }

            RowLayout {
                Layout.fillWidth: true
                spacing: 4

                Repeater {
                    model: categoryLabels
                    delegate: Plasma.ToolButton {
                        id: tab
                        required property int index
                        required property string modelData
                        Layout.fillWidth: true
                        Layout.preferredWidth: 1
                        Layout.minimumWidth: 30
                        Layout.preferredHeight: 31
                        icon.name: categoryIcons[index]
                        Accessible.name: modelData
                        Accessible.description: win.category === index ? "Seçili kategori" : ""
                        ToolTip.visible: hovered
                        ToolTip.delay: 450
                        ToolTip.text: modelData
                        checked: win.category === index && !search.text.trim()
                        onClicked: win.chooseCategory(index)
                    }
                }
            }

            RowLayout {
                visible: options.checked
                Layout.fillWidth: true
                spacing: Kirigami.Units.smallSpacing

                Plasma.Label { text: "Ten rengi" }
                Plasma.ComboBox {
                    id: tones
                    objectName: "emojiTone"
                    readonly property bool popupVisible: popup.visible
                    Layout.fillWidth: true
                    Accessible.name: "Ten rengi"
                    popup.popupType: Popup.Item
                    popup.closePolicy: Popup.CloseOnPressOutside
                    model: ["Tümü", "Varsayılan", "Açık", "Orta açık", "Orta", "Orta koyu", "Koyu"]
                    onActivated: win.applyVariants(false)
                }

                Plasma.Label { text: "Saç" }
                Plasma.ComboBox {
                    id: hair
                    objectName: "emojiHair"
                    Layout.fillWidth: true
                    Accessible.name: "Saç"
                    popup.popupType: Popup.Item
                    popup.closePolicy: Popup.CloseOnPressOutside
                    model: ["Tümü", "Kızıl", "Kıvırcık", "Beyaz", "Kel", "Sarı"]
                    onActivated: win.applyVariants(currentIndex !== 0)
                }

                Plasma.ToolButton {
                    icon.name: "edit-clear"
                    Accessible.name: "Varyant filtrelerini sıfırla"
                    ToolTip.visible: hovered
                    ToolTip.text: Accessible.name
                    enabled: win.filteringVariants
                    onClicked: {
                        tones.currentIndex = 0
                        hair.currentIndex = 0
                        expanded.checked = false
                        win.reload()
                    }
                }
            }

            Plasma.CheckBox {
                id: expanded
                visible: options.checked
                text: "Tüm varyantları göster"
                onToggled: win.applyVariants(false)
            }

            Plasma.Label {
                Layout.fillWidth: true
                text: search.text.trim() ? "Arama sonuçları" : categoryLabels[win.category]
                elide: Text.ElideRight
            }

            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true

                GridView {
                    id: grid
                    objectName: "emojiGrid"
                    anchors.fill: parent
                    anchors.rightMargin: 6
                    model: emojiModel
                    clip: true
                    reuseItems: true
                    cacheBuffer: 112
                    cellWidth: Math.floor(width / win.columns)
                    cellHeight: 53
                    boundsBehavior: Flickable.StopAtBounds
                    keyNavigationEnabled: false
                    Keys.priority: Keys.BeforeItem
                    Keys.onPressed: win.gridKey(event)
                    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                    delegate: Plasma.ItemDelegate {
                        id: tile
                        required property int index
                        required property string glyph
                        required property string turkish
                        required property string english

                        width: grid.cellWidth
                        height: grid.cellHeight
                        highlighted: grid.currentIndex === index
                        focusPolicy: Qt.NoFocus
                        Accessible.name: turkish
                        Accessible.description: english
                        onClicked: {
                            grid.currentIndex = index
                            panel.choose(index)
                        }

                        contentItem: Plasma.Label {
                            text: tile.glyph
                            textFormat: Text.PlainText
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                            font.pixelSize: Kirigami.Units.iconSizes.medium
                        }

                        ToolTip.visible: hovered && win.entered
                        ToolTip.delay: 550
                        ToolTip.text: turkish === english ? turkish : turkish + "\n" + english
                    }
                }

                Plasma.Label {
                    anchors.centerIn: parent
                    visible: !grid.count
                    text: search.text.trim() ? "Eşleşen emoji yok" : category === 0
                                             ? "Henüz emoji kullanılmadı" : "Bu kategoride eşleşme yok"
                }
            }

            RowLayout {
                Layout.fillWidth: true
                Plasma.Label {
                    Layout.fillWidth: true
                    text: panel.status || panel.authorizationError ||
                          (!panel.authorized ? "Otomatik ekleme için KDE klavye izni gerekir."
                                            : "↑↓ Gezin   ·   Enter Ekle   ·   Esc Kapat")
                    wrapMode: Text.Wrap
                    font.pixelSize: 11
                }
                Plasma.Button {
                    visible: !panel.authorized
                    enabled: !panel.authorizing
                    text: panel.authorizing ? "İzin bekleniyor…" : "Klavye izni ver"
                    onClicked: panel.authorize()
                }
            }
        }
    }
}
