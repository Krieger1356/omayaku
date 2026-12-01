pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

// Inline backend & API configuration drawer for the OmaYaku Omarchy overlay.
Rectangle {
    id: drawer

    required property var theme
    property string activeBackend: "google"
    property string deeplApiKey: ""
    property string ollamaUrl: "http://localhost:11434"
    property string ollamaModel: "qwen2.5:7b"
    property string libretranslateUrl: "http://localhost:5000"
    property bool autoTranslate: true

    signal saveRequested(string backend, string deeplKey, string ollamaUrl, string ollamaModel, string libreUrl, bool autoTranslate)
    signal closed()

    readonly property var backends: [
        { id: "google", label: "Google" },
        { id: "lingva", label: "Lingva" },
        { id: "deepl", label: "DeepL" },
        { id: "ollama", label: "Ollama" },
        { id: "libretranslate", label: "LibreTranslate" }
    ]

    color: theme.surface
    border.color: theme.borderSubtle
    border.width: 1
    radius: theme.radius
    implicitHeight: col.implicitHeight + theme.space(24)

    ColumnLayout {
        id: col
        anchors.fill: parent
        anchors.margins: drawer.theme.space(12)
        spacing: drawer.theme.space(10)

        RowLayout {
            Layout.fillWidth: true

            Text {
                text: "TRANSLATION BACKEND"
                font.family: drawer.theme.fontFamily
                font.pixelSize: 11
                font.bold: true
                color: drawer.theme.fgMuted
            }

            Item { Layout.fillWidth: true }

            Text {
                text: "Auto-translate"
                font.family: drawer.theme.fontFamily
                font.pixelSize: 11
                color: drawer.theme.fgMuted
            }

            Rectangle {
                Layout.preferredWidth: 34
                Layout.preferredHeight: 18
                radius: 9
                color: drawer.autoTranslate ? drawer.theme.accent : drawer.theme.borderSubtle

                Rectangle {
                    width: 14
                    height: 14
                    radius: 7
                    y: 2
                    x: drawer.autoTranslate ? 18 : 2
                    color: drawer.autoTranslate ? drawer.theme.accentFg : drawer.theme.fg
                    Behavior on x { NumberAnimation { duration: 120 } }
                }

                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: drawer.autoTranslate = !drawer.autoTranslate
                }
            }
        }

        // Backend pill selector
        Flow {
            Layout.fillWidth: true
            spacing: drawer.theme.space(6)

            Repeater {
                model: drawer.backends

                Rectangle {
                    id: backendPill
                    required property var modelData
                    readonly property bool selected: drawer.activeBackend === modelData.id

                    width: bLabel.implicitWidth + 16
                    height: 26
                    radius: drawer.theme.chipRadius
                    color: backendPill.selected ? drawer.theme.accent : (bHover.containsMouse ? drawer.theme.hover : drawer.theme.card)
                    border.color: backendPill.selected ? drawer.theme.accent : drawer.theme.borderSubtle
                    border.width: 1

                    Text {
                        id: bLabel
                        anchors.centerIn: parent
                        text: backendPill.modelData.label
                        font.family: drawer.theme.fontFamily
                        font.pixelSize: 12
                        font.bold: backendPill.selected
                        color: backendPill.selected ? drawer.theme.accentFg : drawer.theme.fg
                    }

                    MouseArea {
                        id: bHover
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: drawer.activeBackend = backendPill.modelData.id
                    }
                }
            }
        }

        // DeepL settings
        RowLayout {
            Layout.fillWidth: true
            visible: drawer.activeBackend === "deepl"
            spacing: drawer.theme.space(8)

            Text {
                text: "DeepL Key"
                font.family: drawer.theme.fontFamily
                font.pixelSize: 11
                color: drawer.theme.fgMuted
            }

            TextField {
                id: deeplField
                Layout.fillWidth: true
                text: drawer.deeplApiKey
                echoMode: TextInput.Password
                placeholderText: "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx:fx"
                font.family: drawer.theme.fontFamily
                font.pixelSize: 12
                color: drawer.theme.fg
                placeholderTextColor: drawer.theme.fgMuted
                background: Rectangle {
                    color: drawer.theme.bg
                    border.color: deeplField.activeFocus ? drawer.theme.accent : drawer.theme.borderSubtle
                    border.width: 1
                    radius: drawer.theme.chipRadius
                }
                onTextChanged: drawer.deeplApiKey = text
            }
        }

        // Ollama settings
        RowLayout {
            Layout.fillWidth: true
            visible: drawer.activeBackend === "ollama"
            spacing: drawer.theme.space(8)

            TextField {
                id: ollamaUrlField
                Layout.fillWidth: true
                text: drawer.ollamaUrl
                placeholderText: "http://localhost:11434"
                font.family: drawer.theme.fontFamily
                font.pixelSize: 12
                color: drawer.theme.fg
                placeholderTextColor: drawer.theme.fgMuted
                background: Rectangle {
                    color: drawer.theme.bg
                    border.color: ollamaUrlField.activeFocus ? drawer.theme.accent : drawer.theme.borderSubtle
                    border.width: 1
                    radius: drawer.theme.chipRadius
                }
                onTextChanged: drawer.ollamaUrl = text
            }

            TextField {
                id: ollamaModelField
                Layout.preferredWidth: 180
                text: drawer.ollamaModel
                placeholderText: "qwen2.5:7b"
                font.family: drawer.theme.fontFamily
                font.pixelSize: 12
                color: drawer.theme.fg
                placeholderTextColor: drawer.theme.fgMuted
                background: Rectangle {
                    color: drawer.theme.bg
                    border.color: ollamaModelField.activeFocus ? drawer.theme.accent : drawer.theme.borderSubtle
                    border.width: 1
                    radius: drawer.theme.chipRadius
                }
                onTextChanged: drawer.ollamaModel = text
            }
        }

        // LibreTranslate settings
        RowLayout {
            Layout.fillWidth: true
            visible: drawer.activeBackend === "libretranslate"
            spacing: drawer.theme.space(8)

            Text {
                text: "Server URL"
                font.family: drawer.theme.fontFamily
                font.pixelSize: 11
                color: drawer.theme.fgMuted
            }

            TextField {
                id: libreField
                Layout.fillWidth: true
                text: drawer.libretranslateUrl
                placeholderText: "http://localhost:5000"
                font.family: drawer.theme.fontFamily
                font.pixelSize: 12
                color: drawer.theme.fg
                placeholderTextColor: drawer.theme.fgMuted
                background: Rectangle {
                    color: drawer.theme.bg
                    border.color: libreField.activeFocus ? drawer.theme.accent : drawer.theme.borderSubtle
                    border.width: 1
                    radius: drawer.theme.chipRadius
                }
                onTextChanged: drawer.libretranslateUrl = text
            }
        }

        // Save / Cancel row
        RowLayout {
            Layout.fillWidth: true
            spacing: drawer.theme.space(8)

            Item { Layout.fillWidth: true }

            Rectangle {
                Layout.preferredWidth: cancelLbl.implicitWidth + 18
                Layout.preferredHeight: 26
                radius: drawer.theme.chipRadius
                color: cancelHover.containsMouse ? drawer.theme.hover : "transparent"
                border.color: drawer.theme.borderSubtle
                border.width: 1

                Text {
                    id: cancelLbl
                    anchors.centerIn: parent
                    text: "Cancel"
                    font.family: drawer.theme.fontFamily
                    font.pixelSize: 12
                    color: drawer.theme.fgMuted
                }

                MouseArea {
                    id: cancelHover
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: drawer.closed()
                }
            }

            Rectangle {
                Layout.preferredWidth: saveLbl.implicitWidth + 20
                Layout.preferredHeight: 26
                radius: drawer.theme.chipRadius
                color: drawer.theme.accent

                Text {
                    id: saveLbl
                    anchors.centerIn: parent
                    text: "Save"
                    font.family: drawer.theme.fontFamily
                    font.pixelSize: 12
                    font.bold: true
                    color: drawer.theme.accentFg
                }

                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: {
                        drawer.saveRequested(
                            drawer.activeBackend,
                            drawer.deeplApiKey,
                            drawer.ollamaUrl,
                            drawer.ollamaModel,
                            drawer.libretranslateUrl,
                            drawer.autoTranslate
                        )
                    }
                }
            }
        }
    }
}
