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
        anchors.margins: theme.space(12)
        spacing: theme.space(10)

        RowLayout {
            Layout.fillWidth: true

            Text {
                text: "TRANSLATION BACKEND"
                font.family: theme.fontFamily
                font.pixelSize: 11
                font.bold: true
                color: theme.fgMuted
            }

            Item { Layout.fillWidth: true }

            Text {
                text: "Auto-translate"
                font.family: theme.fontFamily
                font.pixelSize: 11
                color: theme.fgMuted
            }

            Rectangle {
                width: 34
                height: 18
                radius: 9
                color: drawer.autoTranslate ? theme.accent : theme.borderSubtle

                Rectangle {
                    width: 14
                    height: 14
                    radius: 7
                    y: 2
                    x: drawer.autoTranslate ? 18 : 2
                    color: drawer.autoTranslate ? theme.accentFg : theme.fg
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
            spacing: theme.space(6)

            Repeater {
                model: drawer.backends

                Rectangle {
                    required property var modelData
                    readonly property bool selected: drawer.activeBackend === modelData.id

                    width: bLabel.implicitWidth + 16
                    height: 26
                    radius: theme.chipRadius
                    color: selected ? theme.accent : (bHover.containsMouse ? theme.hover : theme.card)
                    border.color: selected ? theme.accent : theme.borderSubtle
                    border.width: 1

                    Text {
                        id: bLabel
                        anchors.centerIn: parent
                        text: modelData.label
                        font.family: theme.fontFamily
                        font.pixelSize: 12
                        font.bold: selected
                        color: selected ? theme.accentFg : theme.fg
                    }

                    MouseArea {
                        id: bHover
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: drawer.activeBackend = modelData.id
                    }
                }
            }
        }

        // DeepL settings
        RowLayout {
            Layout.fillWidth: true
            visible: drawer.activeBackend === "deepl"
            spacing: theme.space(8)

            Text {
                text: "DeepL Key"
                font.family: theme.fontFamily
                font.pixelSize: 11
                color: theme.fgMuted
            }

            TextField {
                id: deeplField
                Layout.fillWidth: true
                text: drawer.deeplApiKey
                echoMode: TextInput.Password
                placeholderText: "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx:fx"
                font.family: theme.fontFamily
                font.pixelSize: 12
                color: theme.fg
                placeholderTextColor: theme.fgMuted
                background: Rectangle {
                    color: theme.bg
                    border.color: deeplField.activeFocus ? theme.accent : theme.borderSubtle
                    border.width: 1
                    radius: theme.chipRadius
                }
                onTextChanged: drawer.deeplApiKey = text
            }
        }

        // Ollama settings
        RowLayout {
            Layout.fillWidth: true
            visible: drawer.activeBackend === "ollama"
            spacing: theme.space(8)

            TextField {
                id: ollamaUrlField
                Layout.fillWidth: true
                text: drawer.ollamaUrl
                placeholderText: "http://localhost:11434"
                font.family: theme.fontFamily
                font.pixelSize: 12
                color: theme.fg
                placeholderTextColor: theme.fgMuted
                background: Rectangle {
                    color: theme.bg
                    border.color: ollamaUrlField.activeFocus ? theme.accent : theme.borderSubtle
                    border.width: 1
                    radius: theme.chipRadius
                }
                onTextChanged: drawer.ollamaUrl = text
            }

            TextField {
                id: ollamaModelField
                Layout.preferredWidth: 180
                text: drawer.ollamaModel
                placeholderText: "qwen2.5:7b"
                font.family: theme.fontFamily
                font.pixelSize: 12
                color: theme.fg
                placeholderTextColor: theme.fgMuted
                background: Rectangle {
                    color: theme.bg
                    border.color: ollamaModelField.activeFocus ? theme.accent : theme.borderSubtle
                    border.width: 1
                    radius: theme.chipRadius
                }
                onTextChanged: drawer.ollamaModel = text
            }
        }

        // LibreTranslate settings
        RowLayout {
            Layout.fillWidth: true
            visible: drawer.activeBackend === "libretranslate"
            spacing: theme.space(8)

            Text {
                text: "Server URL"
                font.family: theme.fontFamily
                font.pixelSize: 11
                color: theme.fgMuted
            }

            TextField {
                id: libreField
                Layout.fillWidth: true
                text: drawer.libretranslateUrl
                placeholderText: "http://localhost:5000"
                font.family: theme.fontFamily
                font.pixelSize: 12
                color: theme.fg
                placeholderTextColor: theme.fgMuted
                background: Rectangle {
                    color: theme.bg
                    border.color: libreField.activeFocus ? theme.accent : theme.borderSubtle
                    border.width: 1
                    radius: theme.chipRadius
                }
                onTextChanged: drawer.libretranslateUrl = text
            }
        }

        // Save / Cancel row
        RowLayout {
            Layout.fillWidth: true
            spacing: theme.space(8)

            Item { Layout.fillWidth: true }

            Rectangle {
                width: cancelLbl.implicitWidth + 18
                height: 26
                radius: theme.chipRadius
                color: cancelHover.containsMouse ? theme.hover : "transparent"
                border.color: theme.borderSubtle
                border.width: 1

                Text {
                    id: cancelLbl
                    anchors.centerIn: parent
                    text: "Cancel"
                    font.family: theme.fontFamily
                    font.pixelSize: 12
                    color: theme.fgMuted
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
                width: saveLbl.implicitWidth + 20
                height: 26
                radius: theme.chipRadius
                color: theme.accent

                Text {
                    id: saveLbl
                    anchors.centerIn: parent
                    text: "Save"
                    font.family: theme.fontFamily
                    font.pixelSize: 12
                    font.bold: true
                    color: theme.accentFg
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
